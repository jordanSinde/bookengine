import logging
from datetime import timedelta
from uuid import uuid4

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.models import Booking
from apps.resources.calendar import LOCAL_TIMEZONE

from .models import MAX_ATTEMPTS, NotificationOutbox

logger = logging.getLogger(__name__)
LEASE_DURATION = timedelta(minutes=2)
INITIAL_BACKOFF = timedelta(seconds=30)
DELIVERY_FAILED = "DELIVERY_FAILED"
LEASE_EXPIRED = "LEASE_EXPIRED"


@transaction.atomic(durable=True)
def claim_notification():
    now = timezone.now()
    available = Q(status=NotificationOutbox.Status.PENDING, next_attempt_at__lte=now) | Q(
        status=NotificationOutbox.Status.PROCESSING, lease_until__lte=now
    )
    event = (
        NotificationOutbox.objects.filter(available, booking__slot__resource__lab_run_id=None)
        .order_by("next_attempt_at", "pk")
        .select_for_update(skip_locked=True, no_key=True, of=("self",))
        .first()
    )
    if event is None:
        return None
    if event.attempts >= MAX_ATTEMPTS:
        event.status = NotificationOutbox.Status.FAILED
        event.lease_token = None
        event.lease_until = None
        event.last_error = LEASE_EXPIRED
    else:
        event.status = NotificationOutbox.Status.PROCESSING
        event.attempts += 1
        event.lease_token = uuid4()
        event.lease_until = timezone.now() + LEASE_DURATION
    event.save(update_fields=["status", "attempts", "lease_token", "lease_until", "last_error"])
    return event


def finish_notification(event, *, delivered):
    now = timezone.now()
    if delivered:
        status = NotificationOutbox.Status.SENT
        last_error = ""
    elif event.attempts >= MAX_ATTEMPTS:
        status = NotificationOutbox.Status.FAILED
        last_error = DELIVERY_FAILED
    else:
        status = NotificationOutbox.Status.PENDING
        now += INITIAL_BACKOFF * 2 ** (event.attempts - 1)
        last_error = DELIVERY_FAILED

    return (
        NotificationOutbox.objects.filter(
            pk=event.pk,
            status=NotificationOutbox.Status.PROCESSING,
            lease_token=event.lease_token,
        ).update(
            status=status,
            last_error=last_error,
            next_attempt_at=now,
            lease_token=None,
            lease_until=None,
        )
        == 1
    )


def process_next_notification():
    event = claim_notification()
    if event is None:
        return False
    if event.status == NotificationOutbox.Status.FAILED:
        return True
    try:
        delivered = _send_confirmation(event.booking_id)
    except Exception:
        delivered = False
    if not delivered:
        logger.warning("Notification delivery failed for outbox event %s", event.pk)
    finish_notification(event, delivered=delivered)
    return True


def _send_confirmation(booking_id):
    booking = Booking.objects.select_related("slot__resource", "user").get(pk=booking_id)
    starts_at = booking.slot.starts_at.astimezone(LOCAL_TIMEZONE)
    message = (
        f"Votre réservation {booking.reference} a été confirmée.\n"
        f"{booking.slot.resource.name} — {starts_at:%d/%m/%Y à %H:%M} (Douala).\n"
        f"Tarif : {booking.price_xaf} XAF.\n"
    )
    if booking.status == Booking.Status.CANCELLED:
        message += "Cette réservation a depuis été annulée.\n"
    return (
        send_mail(
            subject=f"BookEngine — Réservation {booking.reference}",
            message=message,
            from_email=None,
            recipient_list=[booking.user.email],
            fail_silently=False,
        )
        == 1
    )
