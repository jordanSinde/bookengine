from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.bookings.errors import BookingError
from apps.bookings.models import Booking
from apps.bookings.selectors import active_holds
from apps.bookings.services import lock_slots

from .calendar import LOCAL_TIMEZONE
from .models import Resource, ResourceImage, Slot, WeeklySchedule
from .services import generate_resource_slots


def _locked_resource(resource_id):
    return get_object_or_404(
        Resource.objects.select_for_update(no_key=True), pk=resource_id, lab_run_id=None
    )


def _audit(actor_id, resource, event_type, *, slot=None):
    AuditEvent.objects.create(
        actor_id=actor_id,
        resource=resource,
        slot=slot,
        type=event_type,
        result="SUCCESS",
    )


def _replace_images(resource, images):
    resource.images.all().delete()
    ResourceImage.objects.bulk_create(ResourceImage(resource=resource, **row) for row in images)


@transaction.atomic
def create_resource(actor_id, **fields):
    images = fields.pop("images", [])
    resource = Resource.objects.create(**fields)
    _replace_images(resource, images)
    _audit(actor_id, resource, AuditEvent.Type.RESOURCE_CREATED)
    return resource


def persist_resource(actor_id, resource_id=None, **fields):
    try:
        if resource_id is None:
            return create_resource(actor_id, **fields)
        return update_resource(actor_id, resource_id, **fields)
    except IntegrityError as exc:
        name = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if name != "resources_resource_slug_key":
            raise
        raise BookingError(
            "INVALID_INPUT",
            "Cette adresse est déjà utilisée.",
            400,
            fields={"slug": ["Cette adresse est déjà utilisée."]},
        ) from exc


@transaction.atomic
def update_resource(actor_id, resource_id, **fields):
    resource = _locked_resource(resource_id)
    images = fields.pop("images", None)
    if fields.get("is_active") is False and resource.is_active:
        now = timezone.now()
        has_hold = active_holds(now).filter(slot__resource=resource).exists()
        has_booking = Booking.objects.filter(
            slot__resource=resource,
            slot__ends_at__gt=now,
            status=Booking.Status.CONFIRMED,
        ).exists()
        if has_hold or has_booking:
            reason = (
                "Un blocage est encore actif."
                if has_hold
                else "Une réservation est en cours ou à venir."
            )
            raise BookingError("RESOURCE_HAS_ALLOCATIONS", reason, 409)

    reactivated = fields.get("is_active") is True and not resource.is_active
    for name, value in fields.items():
        setattr(resource, name, value)
    if fields:
        resource.save(update_fields=[*fields, "updated_at"])
    if images is not None:
        _replace_images(resource, images)
    if reactivated:
        generate_resource_slots(resource, timezone.now())
    if fields or images is not None:
        _audit(actor_id, resource, AuditEvent.Type.RESOURCE_UPDATED)
    return resource


def _has_allocations(slot_ids, now):
    return (
        active_holds(now).filter(slot_id__in=slot_ids).exists()
        or Booking.objects.filter(
            slot_id__in=slot_ids, status=Booking.Status.CONFIRMED, slot__ends_at__gt=now
        ).exists()
    )


@transaction.atomic
def replace_schedule(actor_id, resource_id, intervals):
    resource = _locked_resource(resource_id)
    # Include every persisted future slot, even if it is beyond today's generation horizon.
    candidate_ids = resource.slots.filter(starts_at__gt=timezone.now()).values_list("pk", flat=True)
    slots = lock_slots(candidate_ids)
    now = timezone.now()
    schedule = {row["weekday"]: (row["start_hour"], row["end_hour"]) for row in intervals}
    updated = []
    removed = []
    for slot in slots.values():
        if slot.starts_at <= now:
            continue
        local_start = slot.starts_at.astimezone(LOCAL_TIMEZONE)
        start, end = schedule.get(local_start.weekday(), (0, 0))
        scheduled = start <= local_start.hour < end
        if scheduled != slot.is_scheduled:
            slot.is_scheduled = scheduled
            updated.append(slot)
            if not scheduled:
                removed.append(slot.pk)

    if _has_allocations(removed, now):
        raise BookingError(
            "SCHEDULE_HAS_ALLOCATIONS",
            "Le nouvel horaire retirerait un créneau déjà attribué.",
            409,
        )

    previous = {
        row.weekday: (row.start_hour, row.end_hour) for row in resource.weekly_schedule.all()
    }
    if schedule != previous:
        resource.weekly_schedule.all().delete()
        WeeklySchedule.objects.bulk_create(
            WeeklySchedule(resource=resource, **row) for row in intervals
        )
    Slot.objects.bulk_update(updated, ["is_scheduled"])
    created = generate_resource_slots(resource, now)
    if schedule != previous or updated or created:
        _audit(actor_id, resource, AuditEvent.Type.SCHEDULE_UPDATED)
    return resource, created


@transaction.atomic
def set_slot_open(actor_id, slot_id, *, is_open):
    locator = get_object_or_404(
        Slot.objects.only("resource_id"), pk=slot_id, resource__lab_run_id=None
    )
    resource = _locked_resource(locator.resource_id)
    slot = get_object_or_404(Slot.objects.select_for_update(no_key=True), pk=slot_id)
    now = timezone.now()
    if slot.starts_at <= now or (is_open and (not resource.is_active or not slot.is_scheduled)):
        raise BookingError("SLOT_UNAVAILABLE", "Ce créneau ne peut pas être modifié.", 409)
    if slot.is_open == is_open:
        return slot
    if not is_open and _has_allocations([slot.pk], now):
        raise BookingError("SLOT_HAS_ALLOCATION", "Le créneau est déjà attribué.", 409)
    slot.is_open = is_open
    slot.save(update_fields=["is_open"])
    event_type = AuditEvent.Type.SLOT_OPENED if is_open else AuditEvent.Type.SLOT_CLOSED
    _audit(actor_id, resource, event_type, slot=slot)
    return slot
