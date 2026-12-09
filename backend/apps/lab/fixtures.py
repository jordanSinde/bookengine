from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import Booking, BookingSession, Hold, IdempotencyRecord
from apps.bookings.sessions import Principal
from apps.notifications.models import NotificationOutbox
from apps.resources.calendar import local_date, local_hour
from apps.resources.models import SLOT_DURATION, Resource, Slot


@transaction.atomic
def create_fixture(run_id, identities):
    resource = Resource.objects.create(
        lab_run_id=run_id,
        slug=f"lab-{run_id.hex}",
        name="Créneau du laboratoire",
        type=Resource.Type.MEETING_ROOM,
        capacity=1,
        price_xaf=5000,
    )
    start = local_hour(local_date(timezone.now()) + timedelta(days=1), 10)
    slot = Slot.objects.create(resource=resource, starts_at=start, ends_at=start + SLOT_DURATION)
    users = [
        User(
            email=f"lab-{run_id.hex}-{index}@bookengine.invalid",
            name="Participant",
            is_active=False,
        )
        for index in range(identities)
    ]
    for user in users:
        user.set_unusable_password()
    User.objects.bulk_create(users)
    sessions = BookingSession.objects.bulk_create(
        BookingSession(
            lab_run_id=run_id, user=user, session_digest=sha256(uuid4().bytes).hexdigest()
        )
        for user in users
    )
    principals = [
        Principal(session.pk, session.session_digest, session.user_id, run_id)
        for session in sessions
    ]
    return slot.pk, principals


@transaction.atomic
def remove_fixture(run_id):
    resources = Resource.objects.filter(lab_run_id=run_id)
    slots = Slot.objects.filter(resource__in=resources)
    sessions = BookingSession.objects.filter(lab_run_id=run_id)
    user_ids = list(sessions.values_list("user_id", flat=True))
    bookings = Booking.objects.filter(slot__in=slots)

    NotificationOutbox.objects.filter(booking__in=bookings).delete()
    AuditEvent.objects.filter(resource__in=resources).delete()
    AuditEvent.objects.filter(slot__in=slots).delete()
    AuditEvent.objects.filter(booking__in=bookings).delete()
    IdempotencyRecord.objects.filter(booking__in=bookings).delete()
    bookings.delete()
    Hold.objects.filter(slot__in=slots).delete()
    slots.delete()
    resources.delete()
    sessions.delete()
    User.objects.filter(pk__in=user_ids, is_active=False).delete()
