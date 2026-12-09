from datetime import timedelta
from decimal import Decimal

from django.db.models import Case, Count, Exists, OuterRef, Prefetch, Q, Subquery, Value, When

from apps.audit.models import AuditEvent
from apps.bookings.models import Booking
from apps.bookings.selectors import active_bookings, active_holds, bookings_with_status
from apps.resources.calendar import MINIMUM_BOOKING_LEAD, local_hour
from apps.resources.models import Resource, Slot


def resource_list(filters):
    resources = Resource.objects.filter(lab_run_id=None).prefetch_related(
        "images", "weekly_schedule"
    )
    for field in ("type", "is_active"):
        if field in filters:
            resources = resources.filter(**{field: filters[field]})
    if search := filters.get("search"):
        resources = resources.filter(
            Q(name__icontains=search) | Q(slug__icontains=search) | Q(location__icontains=search)
        )
    return resources.order_by("name", "pk")


def period_resources(filters):
    resources = Resource.objects.filter(lab_run_id=None)
    if "resource_id" in filters:
        resources = resources.filter(pk=filters["resource_id"])
    return resources


def _period_slots(filters):
    start = local_hour(filters["start_date"])
    end = local_hour(filters["end_date"] + timedelta(days=1))
    return Slot.objects.filter(
        resource__in=period_resources(filters),
        starts_at__gte=start,
        starts_at__lt=end,
    )


def calendar_slots(slots, now):
    allocations = active_bookings().filter(slot_id=OuterRef("pk"))
    return slots.annotate(
        booking_id=Subquery(allocations.values("pk")[:1]),
        has_hold=Exists(active_holds(now).filter(slot_id=OuterRef("pk"))),
    ).annotate(
        state=Case(
            When(booking_id__isnull=False, then=Value("BOOKED")),
            When(
                Q(is_open=False) | Q(is_scheduled=False) | Q(resource__is_active=False),
                then=Value("CLOSED"),
            ),
            When(has_hold=True, then=Value("HELD")),
            When(starts_at__gte=now + MINIMUM_BOOKING_LEAD, then=Value("AVAILABLE")),
            default=Value("UNAVAILABLE"),
        )
    )


def calendar(filters, now):
    slots = calendar_slots(_period_slots(filters), now)
    return (
        period_resources(filters)
        .order_by("name", "pk")
        .prefetch_related(
            Prefetch("slots", queryset=slots),
        )
    )


def statistics(filters, now):
    slots = _period_slots(filters)
    booking_rows = Booking.objects.filter(slot__in=slots)
    open_slots = slots.filter(is_open=True, is_scheduled=True).filter(
        Q(resource__is_active=True) | Q(starts_at__lte=now)
    )
    counts = open_slots.aggregate(
        available=Count("pk", distinct=True),
        occupied=Count(
            "pk",
            distinct=True,
            filter=Q(bookings__status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED]),
        ),
    )
    available_count, occupied_count = counts["available"], counts["occupied"]
    conflicts = AuditEvent.objects.filter(
        slot__in=slots,
        type=AuditEvent.Type.HOLD_CONFLICT,
    )
    return {
        "start_date": filters["start_date"],
        "end_date": filters["end_date"],
        "confirmed": booking_rows.filter(
            status__in=[Booking.Status.CONFIRMED, Booking.Status.COMPLETED]
        ).count(),
        "cancelled": booking_rows.filter(status=Booking.Status.CANCELLED).count(),
        "active_resources": period_resources(filters).filter(is_active=True).count(),
        "open_slots": available_count,
        "occupied_slots": occupied_count,
        "occupancy_rate": Decimal(100) * occupied_count / available_count
        if available_count
        else None,
        "booking_conflicts": conflicts.count(),
    }


def manager_bookings(filters, now):
    bookings = Booking.objects.filter(slot__resource__lab_run_id=None).select_related(
        "slot__resource", "user"
    )
    if search := filters.get("search"):
        bookings = bookings.filter(
            Q(reference__icontains=search)
            | Q(user__name__icontains=search)
            | Q(user__email__icontains=search)
        )
    if client := filters.get("client"):
        bookings = bookings.filter(
            Q(user__name__icontains=client) | Q(user__email__icontains=client)
        )
    for name, lookup in (
        ("reference", "reference__icontains"),
        ("resource_id", "slot__resource_id"),
        ("date", "slot__starts_at__date"),
    ):
        if name in filters:
            bookings = bookings.filter(**{lookup: filters[name]})
    if "status" in filters:
        bookings = bookings_with_status(bookings, filters["status"], now)
    return bookings.order_by("-slot__starts_at", "-pk")
