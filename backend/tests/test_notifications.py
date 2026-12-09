from datetime import UTC, datetime, timedelta
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import Booking, BookingSession, Hold
from apps.bookings.reservations import cancel_booking, confirm_booking
from apps.bookings.services import create_hold
from apps.bookings.sessions import Principal
from apps.notifications import services
from apps.notifications.models import MAX_ATTEMPTS, NotificationOutbox
from apps.resources.models import Resource, Slot
from tests.concurrency import run_concurrently

pytestmark = pytest.mark.django_db


@pytest.fixture
def clock(monkeypatch):
    clock = [datetime(2027, 1, 5, 8, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    return clock


@pytest.fixture
def principal():
    user = User.objects.create_user(email="notification@example.invalid", name="Client Test")
    session = BookingSession.objects.create(session_digest=uuid4().hex, user=user)
    return Principal(session.pk, session.session_digest, user.pk)


def new_slot(resource, start):
    return Slot.objects.create(
        resource=resource,
        starts_at=start,
        ends_at=start + timedelta(hours=1),
    )


@pytest.fixture
def booking(principal, clock):
    resource = Resource.objects.create(
        slug="notification-test",
        name="Atelier test",
        type=Resource.Type.MEETING_ROOM,
        location="Douala",
        capacity=6,
        price_xaf=5500,
    )
    slot = new_slot(resource, clock[0] + timedelta(hours=1))
    hold = create_hold(principal, slot.pk).hold
    booking, created = confirm_booking(principal, hold.pk, key="send-confirmation")
    assert created
    return booking


@pytest.mark.django_db(transaction=True)
def test_worker_once_persists_expiry_completion_and_durable_local_email(
    booking,
    principal,
    clock,
    settings,
    tmp_path,
):
    settings.EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    settings.EMAIL_FILE_PATH = str(tmp_path)
    cancelled_slot = new_slot(booking.slot.resource, booking.slot.starts_at + timedelta(hours=1))
    cancelled_hold = create_hold(principal, cancelled_slot.pk).hold
    cancelled, _ = confirm_booking(principal, cancelled_hold.pk, key="cancelled-booking")
    cancel_booking(principal, cancelled.pk)
    future = new_slot(booking.slot.resource, booking.slot.starts_at + timedelta(hours=3))
    expired_hold = create_hold(principal, future.pk).hold
    clock[0] = cancelled_slot.ends_at

    output = StringIO()
    call_command("run_worker", once=True, batch_size=10, stdout=output)
    assert (
        output.getvalue().strip()
        == "Expired holds: 1. Completed bookings: 1. Outbox entries processed: 2."
    )
    booking.refresh_from_db()
    cancelled.refresh_from_db()
    expired_hold.refresh_from_db()
    assert booking.status == Booking.Status.COMPLETED
    assert cancelled.status == Booking.Status.CANCELLED
    assert expired_hold.status == Hold.Status.EXPIRED
    assert AuditEvent.objects.filter(type="BOOKING_COMPLETED", booking=booking).count() == 1
    assert NotificationOutbox.objects.filter(status="SENT", attempts=1).count() == 2
    messages = sorted(tmp_path.glob("*.log"))
    contents = "".join(path.read_text() for path in messages)
    assert contents.count("5500 XAF.") == 2
    assert booking.reference in contents
    assert "notification@example.invalid" in contents
    assert "5500 XAF" in contents

    call_command("run_worker", once=True, batch_size=10, stdout=StringIO())
    assert "".join(path.read_text() for path in sorted(tmp_path.glob("*.log"))) == contents
    assert Booking.objects.count() == 2


def test_delivery_failure_schedules_retry_without_reverting_booking(
    booking, clock, monkeypatch, caplog
):
    calls = []

    def flaky_sender(booking_id):
        calls.append(booking_id)
        if len(calls) == 1:
            raise RuntimeError("example-sensitive-provider-detail")
        return True

    monkeypatch.setattr(services, "_send_confirmation", flaky_sender)
    assert services.process_next_notification()
    event = NotificationOutbox.objects.get()
    assert event.status == NotificationOutbox.Status.PENDING
    assert event.attempts == 1
    assert event.last_error == "DELIVERY_FAILED"
    assert "example-sensitive-provider-detail" not in caplog.text
    assert event.next_attempt_at == clock[0] + timedelta(seconds=30)
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CONFIRMED

    clock[0] = event.next_attempt_at - timedelta(microseconds=1)
    assert services.process_next_notification() is False
    clock[0] = event.next_attempt_at
    assert services.process_next_notification()
    event.refresh_from_db()
    assert event.status == NotificationOutbox.Status.SENT
    assert event.attempts == 2
    assert event.last_error == ""
    assert calls == [booking.pk, booking.pk]


def test_permanent_failure_uses_bounded_exponential_backoff(booking, clock, monkeypatch):
    monkeypatch.setattr(services, "_send_confirmation", lambda _: False)
    event = NotificationOutbox.objects.get()
    for seconds in (30, 60, 120, 240):
        assert services.process_next_notification()
        event.refresh_from_db()
        assert event.status == NotificationOutbox.Status.PENDING
        assert event.next_attempt_at == clock[0] + timedelta(seconds=seconds)
        clock[0] = event.next_attempt_at
    assert services.process_next_notification()
    event.refresh_from_db()
    assert event.attempts == MAX_ATTEMPTS
    assert event.status == NotificationOutbox.Status.FAILED
    clock[0] += timedelta(days=1)
    assert services.process_next_notification() is False
    assert Booking.objects.get(pk=booking.pk).status == Booking.Status.CONFIRMED


def test_worker_restart_reclaims_lease_and_cannot_be_overwritten_by_old_worker(booking, clock):
    old = services.claim_notification()
    assert old.status == NotificationOutbox.Status.PROCESSING
    assert services.claim_notification() is None

    clock[0] = old.lease_until
    reclaimed = services.claim_notification()
    assert reclaimed.pk == old.pk
    assert reclaimed.attempts == 2
    assert reclaimed.lease_token != old.lease_token
    assert services.finish_notification(old, delivered=False) is False
    assert services.finish_notification(reclaimed, delivered=True)
    assert NotificationOutbox.objects.get().status == NotificationOutbox.Status.SENT
    assert Booking.objects.get().pk == booking.pk


def test_exhausted_expired_lease_is_terminal_without_an_extra_send(booking, clock, monkeypatch):
    NotificationOutbox.objects.filter(booking=booking).update(attempts=MAX_ATTEMPTS - 1)
    lease = services.claim_notification()
    assert lease.attempts == MAX_ATTEMPTS
    clock[0] = lease.lease_until

    def unexpected_send(_):
        pytest.fail("The worker must not send again after the final attempt.")

    monkeypatch.setattr(services, "_send_confirmation", unexpected_send)
    assert services.process_next_notification()
    event = NotificationOutbox.objects.get()
    assert event.status == NotificationOutbox.Status.FAILED
    assert event.last_error == "LEASE_EXPIRED"
    assert event.attempts == MAX_ATTEMPTS
    assert event.lease_token is None


@pytest.mark.django_db(transaction=True)
def test_concurrent_workers_claim_once_and_send_outside_transaction(booking, monkeypatch):
    deliveries = []

    def record_delivery(booking_id):
        assert not connection.in_atomic_block
        assert NotificationOutbox.objects.get().status == NotificationOutbox.Status.PROCESSING
        deliveries.append(booking_id)
        return True

    monkeypatch.setattr(services, "_send_confirmation", record_delivery)
    results = run_concurrently(
        [services.process_next_notification, services.process_next_notification]
    )
    assert sorted(results) == [False, True]
    assert deliveries == [booking.pk]
    assert NotificationOutbox.objects.get().status == NotificationOutbox.Status.SENT
