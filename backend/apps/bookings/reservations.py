from hashlib import sha256
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.notifications.models import NotificationOutbox
from apps.resources.models import Resource

from .errors import BookingError, hold_expired, hold_not_found
from .models import Booking, Hold, IdempotencyRecord
from .selectors import active_bookings
from .services import expire_locked_holds, lock_slots
from .sessions import lock_principal


def _require_account(principal):
    if principal.user_id is None:
        raise BookingError("AUTH_REQUIRED", "Connectez-vous pour continuer.", 403)


def confirm_booking(principal, hold_id, key):
    _require_account(principal)
    request_hash = sha256(hold_id.bytes).hexdigest()
    with transaction.atomic():
        owned = Hold.objects.filter(
            user_id=principal.user_id, pk=hold_id, slot__resource__lab_run_id=principal.lab_run_id
        )
        location = owned.values_list("slot_id", "slot__resource_id").first()
        if location:
            slot_id, resource_id = location
            resource = Resource.objects.select_for_update(no_key=True).get(pk=resource_id)

        lock_principal(principal)
        records = IdempotencyRecord.objects.filter(
            user_id=principal.user_id,
            operation=IdempotencyRecord.Operation.CONFIRM,
        )
        record = records.filter(key=key).first()
        if record and record.request_hash != request_hash:
            raise BookingError(
                "IDEMPOTENCY_CONFLICT",
                "Cette clé est déjà associée à un autre blocage.",
                409,
            )
        if location is None:
            raise hold_not_found()

        slot = lock_slots([slot_id])[slot_id]
        hold = owned.select_for_update(no_key=True, of=("self",)).get()
        existing = Booking.objects.filter(hold=hold, user_id=principal.user_id).first()
        if existing is not None:
            if record is None:
                records.create(
                    user_id=principal.user_id,
                    operation=IdempotencyRecord.Operation.CONFIRM,
                    key=key,
                    request_hash=request_hash,
                    booking=existing,
                )
            return existing, False

        now = timezone.now()
        if hold.status == Hold.Status.EXPIRED:
            raise hold_expired()
        if hold.status == Hold.Status.HELD and hold.expires_at <= now:
            expire_locked_holds([hold], now)
        else:
            if (
                hold.status != Hold.Status.HELD
                or not resource.is_active
                or not slot.is_bookable
                or slot.starts_at <= now
                or active_bookings().filter(slot=slot).exists()
            ):
                raise BookingError("SLOT_UNAVAILABLE", "Ce créneau n’est plus disponible.", 409)

            booking_id = uuid4()
            booking = Booking.objects.create(
                id=booking_id,
                reference=f"BE-{booking_id.hex.upper()}",
                slot=slot,
                hold=hold,
                user_id=principal.user_id,
                price_xaf=hold.price_xaf,
                created_at=now,
            )
            hold.status = Hold.Status.CONSUMED
            hold.save(update_fields=["status"])
            records.create(
                user_id=principal.user_id,
                operation=IdempotencyRecord.Operation.CONFIRM,
                key=key,
                request_hash=request_hash,
                booking=booking,
            )
            _booking_event(
                booking, AuditEvent.Type.BOOKING_CONFIRMED, principal.user_id, resource.pk
            )
            NotificationOutbox.objects.create(
                booking=booking,
                event_type=NotificationOutbox.EventType.BOOKING_CONFIRMED,
                next_attempt_at=now,
            )
            return booking, True

    # The exact deadline is inclusive and the expiry must survive the HTTP 410.
    raise hold_expired()


@transaction.atomic
def cancel_booking(principal, booking_id, *, as_manager=False, reason=""):
    _require_account(principal)
    lock_principal(principal)
    bookings = Booking.objects.filter(
        pk=booking_id, slot__resource__lab_run_id=principal.lab_run_id
    )
    if as_manager:
        if not User.objects.filter(pk=principal.user_id, role=User.Role.MANAGER).exists():
            raise BookingError("FORBIDDEN", "Cette action n’est pas autorisée.", 403)
    else:
        bookings = bookings.filter(user_id=principal.user_id)

    reason = reason.strip()
    if (as_manager and not reason) or len(reason) > 500:
        raise BookingError(
            "INVALID_INPUT",
            "Indiquez un motif valide.",
            400,
            fields={"reason": ["Un motif de 500 caractères maximum est requis."]},
        )
    slot_id = bookings.values_list("slot_id", flat=True).first()
    if slot_id is None:
        raise BookingError("NOT_FOUND", "Cette réservation est introuvable.", 404)

    slot = lock_slots([slot_id])[slot_id]
    booking = bookings.select_for_update(no_key=True, of=("self",)).get()
    if booking.status == Booking.Status.CANCELLED:
        return booking

    now = timezone.now()
    if booking.status != Booking.Status.CONFIRMED or slot.starts_at <= now:
        raise BookingError(
            "BOOKING_NOT_CANCELLABLE",
            "Annulez la réservation avant le début du créneau.",
            409,
        )

    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = now
    booking.cancellation_reason = reason
    booking.save(update_fields=["status", "cancelled_at", "cancellation_reason"])
    _booking_event(booking, AuditEvent.Type.BOOKING_CANCELLED, principal.user_id, slot.resource_id)
    return booking


@transaction.atomic
def complete_bookings(*, batch_size=100):
    if not 1 <= batch_size <= 500:
        raise ValueError("batch_size must be between 1 and 500")

    confirmed = Booking.objects.filter(
        status=Booking.Status.CONFIRMED, slot__resource__lab_run_id=None
    )
    batch = list(
        confirmed.filter(slot__ends_at__lte=timezone.now())
        .order_by("slot__ends_at", "pk")
        .values_list("pk", "slot_id")[:batch_size]
    )
    if not batch:
        return 0

    slots = lock_slots(slot_id for _, slot_id in batch)
    bookings = list(confirmed.filter(pk__in=[pk for pk, _ in batch]).select_for_update(no_key=True))
    now = timezone.now()
    completed = [booking for booking in bookings if slots[booking.slot_id].ends_at <= now]
    for booking in completed:
        booking.status = Booking.Status.COMPLETED
    Booking.objects.bulk_update(completed, ["status"])
    AuditEvent.objects.bulk_create(
        [
            AuditEvent(
                type=AuditEvent.Type.BOOKING_COMPLETED,
                booking=booking,
                slot_id=booking.slot_id,
                resource_id=slots[booking.slot_id].resource_id,
                result=booking.status,
            )
            for booking in completed
        ]
    )
    return len(completed)


def _booking_event(booking, event_type, actor_id, resource_id):
    AuditEvent.objects.create(
        type=event_type,
        actor_id=actor_id,
        booking=booking,
        slot_id=booking.slot_id,
        resource_id=resource_id,
        result=booking.status,
    )
