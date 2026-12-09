from datetime import timedelta

from django.db.models import Exists, OuterRef

from apps.bookings.selectors import active_bookings, active_holds

from .calendar import MINIMUM_BOOKING_LEAD, local_hour
from .models import Resource, Slot


def public_resources():
    return Resource.objects.filter(is_active=True, lab_run_id=None).prefetch_related("images")


def search_resources(filters, now):
    resources = public_resources()
    fields = {
        "type": "type",
        "capacity": "capacity__gte",
        "min_price": "price_xaf__gte",
        "max_price": "price_xaf__lte",
        "equipment": "equipment__contains",
    }
    resources = resources.filter(
        **{lookup: filters[name] for name, lookup in fields.items() if name in filters}
    )

    if "date" in filters:
        day = filters["date"]
        matching_slots = day_slots(Slot.objects.filter(resource_id=OuterRef("pk")), day)
        matching_slots = matching_slots.filter(
            is_open=True, is_scheduled=True, starts_at__gte=now + MINIMUM_BOOKING_LEAD
        )
        matching_slots = matching_slots.filter(
            ~Exists(active_holds(now).filter(slot_id=OuterRef("pk"))),
            ~Exists(active_bookings().filter(slot_id=OuterRef("pk"))),
        )
        if "start" in filters:
            start = local_hour(day, filters["start"])
            if "end" in filters:
                matching_slots = matching_slots.filter(
                    starts_at__gte=start, ends_at__lte=local_hour(day, filters["end"])
                )
            else:
                matching_slots = matching_slots.filter(starts_at=start)
        resources = resources.filter(Exists(matching_slots))

    return resources.order_by(filters.get("sort", "name"), "pk")


def day_slots(slots, day):
    return slots.filter(
        starts_at__gte=local_hour(day), starts_at__lt=local_hour(day + timedelta(days=1))
    )


def slots_with_allocation_state(slots, now, principal):
    holds = active_holds(now).filter(slot_id=OuterRef("pk"))
    slots = slots.annotate(
        held=Exists(holds), booked=Exists(active_bookings().filter(slot_id=OuterRef("pk")))
    )
    if principal is not None:
        slots = slots.annotate(is_mine=Exists(holds.filter(principal.hold_owner())))
    return slots
