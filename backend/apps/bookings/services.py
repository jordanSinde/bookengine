from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.resources.calendar import BOOKING_HORIZON_DAYS, local_date, local_hour
from apps.resources.models import Resource, Slot

from .errors import BookingError, hold_expired, hold_not_found
from .models import HOLD_DURATION, Hold
from .selectors import active_bookings
from .sessions import lock_principal

ACTIVE_HOLD_CONSTRAINTS = {
    "hold_one_held_per_slot",
    "hold_one_held_per_session",
    "hold_one_held_per_account",
}


@dataclass(frozen=True)
class HoldResult:
    hold: Hold
    server_now: datetime
    created: bool = False


def lock_slots(slot_ids):
    return {
        slot.pk: slot
        for slot in Slot.objects.filter(pk__in=slot_ids)
        .order_by("pk")
        .select_for_update(no_key=True)
    }


def _lock_held_candidates(scope, *, additional_slot_ids=()):
    held = Hold.objects.filter(scope, status=Hold.Status.HELD)
    slot_ids = set(held.values_list("slot_id", flat=True))
    slots = lock_slots(slot_ids.union(additional_slot_ids))
    holds = list(held.filter(slot_id__in=slots).select_for_update(of=("self",)))
    return slots, holds


def expire_locked_holds(holds, now):
    expired = [hold for hold in holds if hold.expires_at <= now]
    for hold in expired:
        hold.status = Hold.Status.EXPIRED
    Hold.objects.bulk_update(expired, ["status"])
    AuditEvent.objects.bulk_create(
        [
            AuditEvent(
                type=AuditEvent.Type.HOLD_EXPIRED,
                actor_id=hold.user_id,
                slot_id=hold.slot_id,
                result=hold.status,
            )
            for hold in expired
        ]
    )
    return len(expired)


def create_hold(principal, slot_id, *, capacity=None):
    try:
        return _create_with_locks(principal, slot_id, capacity)
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint not in ACTIVE_HOLD_CONSTRAINTS:
            raise
    # A conflicting write may have committed while the unique index was checked.
    return _create_with_locks(principal, slot_id, capacity)


def _create_with_locks(principal, slot_id, capacity):
    with transaction.atomic():
        resource_id = (
            Slot.objects.filter(pk=slot_id, resource__lab_run_id=principal.lab_run_id)
            .values_list("resource_id", flat=True)
            .first()
        )
        if resource_id is None:
            raise BookingError("NOT_FOUND", "Ce créneau est introuvable.", 404)

        # Resource -> user -> booking session -> sorted slots -> existing holds.
        resource = Resource.objects.select_for_update(no_key=True).filter(pk=resource_id).first()
        session = lock_principal(principal)
        slots, holds = _lock_held_candidates(
            principal.hold_owner() | Q(slot_id=slot_id), additional_slot_ids=[slot_id]
        )
        slot = slots.get(slot_id)
        if slot is None or resource is None or slot.resource_id != resource.pk:
            raise BookingError("NOT_FOUND", "Ce créneau est introuvable.", 404)
        now = timezone.now()
        expire_locked_holds(holds, now)

        try:
            return _allocate(session, resource, slot, holds, now, capacity)
        except BookingError as exc:
            if exc.status == 409:
                event = AuditEvent.objects.create(
                    type=AuditEvent.Type.HOLD_CONFLICT,
                    actor_id=principal.user_id,
                    slot=slot,
                    result=exc.data["code"],
                )
                exc.data["correlation_id"] = str(event.correlation_id)
            error = exc

    # A business error can follow a valid expiration. Commit that transition first.
    raise error


def _allocate(session, resource, slot, holds, now, capacity):
    held = [hold for hold in holds if hold.status == Hold.Status.HELD]
    for hold in held:
        owns_hold = (
            hold.user_id == session.user_id
            if session.user_id is not None
            else hold.user_id is None and hold.booking_session_id == session.pk
        )
        if owns_hold:
            if hold.slot_id == slot.pk:
                return HoldResult(hold, now)
            raise BookingError(
                "HOLD_ALREADY_ACTIVE",
                "Abandonnez votre blocage actuel avant de choisir un autre créneau.",
                409,
                hold_id=str(hold.pk),
            )

    expires_at = now + HOLD_DURATION
    horizon = local_hour(local_date(now) + timedelta(days=BOOKING_HORIZON_DAYS))
    if (
        not resource.is_active
        or not slot.is_bookable
        or not expires_at <= slot.starts_at < horizon
        or held
        or active_bookings().filter(slot_id=slot.pk).exists()
    ):
        raise BookingError("SLOT_UNAVAILABLE", "Ce créneau n’est plus disponible.", 409)
    if capacity is not None and capacity > resource.capacity:
        raise BookingError(
            "INVALID_INPUT",
            "La capacité demandée dépasse celle de la ressource.",
            400,
            fields={"capacity": ["Réduisez le nombre de participants."]},
        )

    hold = Hold.objects.create(
        slot=slot,
        booking_session=session,
        user_id=session.user_id,
        created_at=now,
        expires_at=expires_at,
        price_xaf=resource.price_xaf,
    )
    AuditEvent.objects.create(
        type=AuditEvent.Type.HOLD_CREATED, actor_id=hold.user_id, slot=slot, result=hold.status
    )
    return HoldResult(hold, now, created=True)


def cancel_hold(principal, hold_id):
    with transaction.atomic():
        lock_principal(principal)
        owned = Hold.objects.filter(
            principal.hold_owner(), pk=hold_id, slot__resource__lab_run_id=principal.lab_run_id
        )
        slot_id = owned.values_list("slot_id", flat=True).first()
        if slot_id is None:
            raise hold_not_found()
        lock_slots([slot_id])
        hold = owned.select_for_update(of=("self",)).get()
        now = timezone.now()
        if hold.status == Hold.Status.CANCELLED:
            return HoldResult(hold, now)
        if hold.status == Hold.Status.CONSUMED:
            raise BookingError("HOLD_NOT_CANCELLABLE", "Ce blocage a déjà été confirmé.", 409)

        if hold.status == Hold.Status.HELD:
            expire_locked_holds([hold], now)
        if hold.status == Hold.Status.HELD:
            hold.status = Hold.Status.CANCELLED
            hold.save(update_fields=["status"])
            AuditEvent.objects.create(
                type=AuditEvent.Type.HOLD_CANCELLED,
                actor_id=hold.user_id,
                slot_id=slot_id,
                result=hold.status,
            )
            return HoldResult(hold, now)

    raise hold_expired()


def attach_anonymous_hold(previous_session, current_session):
    """Transfer under the caller's destination user and previous session locks."""
    user_id = current_session.user_id
    _, holds = _lock_held_candidates(
        Q(booking_session=previous_session, user__isnull=True) | Q(user_id=user_id)
    )
    expire_locked_holds(holds, timezone.now())
    active = [hold for hold in holds if hold.status == Hold.Status.HELD]
    anonymous_hold = next((hold for hold in active if hold.user_id is None), None)
    if anonymous_hold is None:
        return None

    account_hold = next((hold for hold in active if hold.user_id == user_id), None)
    if account_hold is not None:
        anonymous_hold.status = Hold.Status.CANCELLED
        anonymous_hold.save(update_fields=["status"])
        AuditEvent.objects.create(
            type=AuditEvent.Type.HOLD_CANCELLED,
            actor_id=user_id,
            slot_id=anonymous_hold.slot_id,
            result="ACCOUNT_HOLD_KEPT",
        )
        return {"status": "ACCOUNT_HOLD_KEPT", "hold_id": str(account_hold.pk)}

    anonymous_hold.booking_session = current_session
    anonymous_hold.user_id = user_id
    anonymous_hold.save(update_fields=["booking_session", "user"])
    AuditEvent.objects.create(
        type=AuditEvent.Type.HOLD_ATTACHED,
        actor_id=user_id,
        slot_id=anonymous_hold.slot_id,
        result=anonymous_hold.status,
    )
    return {"status": "ATTACHED", "hold_id": str(anonymous_hold.pk)}


@transaction.atomic
def expire_holds(*, batch_size=100):
    if not 1 <= batch_size <= 500:
        raise ValueError("batch_size must be between 1 and 500")

    candidates = Hold.objects.filter(
        status=Hold.Status.HELD, expires_at__lte=timezone.now(), slot__resource__lab_run_id=None
    )
    batch = list(candidates.order_by("expires_at", "pk").values_list("pk", "slot_id")[:batch_size])
    if not batch:
        return 0

    lock_slots(slot_id for _, slot_id in batch)
    holds = list(
        Hold.objects.filter(
            pk__in=[hold_id for hold_id, _ in batch], status=Hold.Status.HELD
        ).select_for_update(no_key=True)
    )
    return expire_locked_holds(holds, timezone.now())
