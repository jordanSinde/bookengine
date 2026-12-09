from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import Booking, Hold, IdempotencyRecord
from apps.bookings.services import expire_holds
from apps.notifications.models import NotificationOutbox
from apps.resources.calendar import local_date
from apps.resources.models import Resource, Slot
from tests.concurrency import run_concurrently

pytestmark = pytest.mark.django_db


@pytest.fixture
def clock(monkeypatch):
    clock = [datetime(2027, 1, 3, 22, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    return clock


@pytest.fixture
def resource():
    return Resource.objects.create(
        name="Atelier test",
        slug="atelier-test",
        type=Resource.Type.MEETING_ROOM,
        location="Douala",
        capacity=8,
        price_xaf=5000,
    )


def next_slot(resource, start):
    return Slot.objects.create(
        resource=resource,
        starts_at=start,
        ends_at=start + timedelta(hours=1),
    )


@pytest.fixture
def slot(resource, clock):
    return next_slot(resource, clock[0] + timedelta(hours=1))


@pytest.fixture
def account():
    return User.objects.create_user(email="owner@example.invalid", name="Client Test")


def browser(account=None):
    client = APIClient(enforce_csrf_checks=True)
    if account is not None:
        client.force_login(account)
    assert client.get(reverse("auth-csrf")).status_code == 200
    return client


@pytest.fixture
def client(account, clock):
    return browser(account)


@pytest.fixture(autouse=True)
def clean_throttles():
    cache.clear()
    yield
    cache.clear()


def post(client, name, data=None, *, args=(), **headers):
    return client.post(
        reverse(name, args=args),
        {} if data is None else data,
        format="json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        **headers,
    )


def request_hold(client, slot):
    return post(client, "hold-create", {"slot_id": str(slot.pk)})


def confirm(client, hold_id, key="checkout-a"):
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key is not None else {}
    return post(client, "booking-confirm", {"hold_id": str(hold_id)}, **headers)


@pytest.fixture
def hold(client, slot):
    response = request_hold(client, slot)
    assert response.status_code == 201, response.json()
    return Hold.objects.get(pk=response.json()["id"])


@pytest.fixture
def booking(client, hold):
    response = confirm(client, hold.pk)
    assert response.status_code == 201
    return Booking.objects.get(pk=response.json()["id"])


def test_confirmation_snapshots_price_and_links_hold_audit_and_outbox(client, hold, resource):
    Resource.objects.filter(pk=resource.pk).update(price_xaf=8000)
    first = confirm(client, hold.pk)
    assert first.status_code == 201
    payload = first.json()
    assert payload["price_xaf"] == 5000
    assert payload["status"] == "CONFIRMED"
    assert payload["can_cancel"] is True
    hold.refresh_from_db()
    assert hold.status == Hold.Status.CONSUMED
    assert client.get(reverse("hold-detail", args=[hold.pk])).json()["booking_id"] == payload["id"]
    assert client.get(reverse("hold-current")).json()["hold"] is None
    assert client.get(reverse("booking-detail", args=[payload["id"]])).json() == payload
    assert (
        AuditEvent.objects.filter(type="BOOKING_CONFIRMED", booking_id=payload["id"]).count() == 1
    )
    assert NotificationOutbox.objects.get(booking_id=payload["id"]).status == "PENDING"

    for key in ["checkout-a", "checkout-b"]:
        replay = confirm(client, hold.pk, key=key)
        assert replay.status_code == 200
        assert replay.json() == payload
    assert IdempotencyRecord.objects.count() == 2
    assert Booking.objects.count() == 1
    assert NotificationOutbox.objects.count() == 1


def test_replay_key_is_bound_to_payload_and_returns_current_status(client, booking, slot):
    cancellation = post(client, "booking-cancel", args=[booking.pk])
    assert cancellation.status_code == 200
    assert cancellation.json()["status"] == "CANCELLED"
    replacement = request_hold(client, slot)
    assert replacement.status_code == 201

    replay = confirm(client, booking.hold_id)
    assert replay.status_code == 200
    assert replay.json()["status"] == "CANCELLED"
    assert replay.json()["reference"] == booking.reference
    conflict = confirm(client, replacement.json()["id"])
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert Hold.objects.get(pk=replacement.json()["id"]).status == Hold.Status.HELD
    assert IdempotencyRecord.objects.count() == 1

    new_booking = confirm(client, replacement.json()["id"], key="checkout-new")
    assert new_booking.status_code == 201
    assert new_booking.json()["reference"] != booking.reference
    assert Booking.objects.filter(slot=slot).count() == 2
    assert Booking.objects.filter(slot=slot, status="CONFIRMED").count() == 1


def test_booked_slot_is_hidden_from_date_search_and_released_on_cancellation(
    client,
    booking,
    slot,
    clock,
):
    competitor = browser()
    date_filter = {"date": local_date(slot.starts_at).isoformat()}
    slots_url = reverse("resource-slots", args=[slot.resource_id])
    assert competitor.get(slots_url, date_filter).json()["slots"][0]["state"] == "BOOKED"
    assert competitor.get(reverse("resource-list"), date_filter).json()["count"] == 0
    attempt = request_hold(competitor, slot)
    assert attempt.status_code == 409
    assert attempt.json()["code"] == "SLOT_UNAVAILABLE"

    for _ in range(2):
        assert post(client, "booking-cancel", args=[booking.pk]).status_code == 200
    assert AuditEvent.objects.filter(type="BOOKING_CANCELLED", booking=booking).count() == 1
    assert competitor.get(slots_url, date_filter).json()["slots"][0]["state"] == "AVAILABLE"
    assert competitor.get(reverse("resource-list"), date_filter).json()["count"] == 1
    assert request_hold(competitor, slot).status_code == 201


def test_confirmation_at_exact_deadline_persists_expiry(client, hold, clock):
    clock[0] = hold.expires_at
    response = confirm(client, hold.pk)
    assert response.status_code == 410
    assert response.json()["code"] == "HOLD_EXPIRED"
    hold.refresh_from_db()
    assert hold.status == Hold.Status.EXPIRED
    assert not Booking.objects.exists()
    assert not IdempotencyRecord.objects.exists()
    assert not NotificationOutbox.objects.exists()


@pytest.mark.parametrize("key", [None, "space not allowed", "a" * 129])
def test_validation_rejects_missing_and_invalid_idempotency_keys(client, hold, key):
    response = confirm(client, hold.pk, key=key)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"
    assert "key" in response.json()["fields"]
    assert not Booking.objects.exists()


def test_confirmation_requires_header_even_if_key_is_supplied_in_json(client, hold):
    response = post(client, "booking-confirm", {"hold_id": str(hold.pk), "key": "checkout-body"})
    assert response.status_code == 400
    response = post(client, "booking-confirm", [], HTTP_IDEMPOTENCY_KEY="checkout-a")
    assert response.status_code == 400
    assert not Booking.objects.exists()


def test_confirmation_rolls_back_if_outbox_write_fails(client, hold, monkeypatch):
    def fail(**fields):
        raise RuntimeError("Test outbox failure")

    with monkeypatch.context() as failure:
        failure.setattr(NotificationOutbox.objects, "create", fail)
        result = confirm(client, hold.pk)
        assert result.status_code == 500
        assert result.json()["code"] == "INTERNAL_ERROR"
        assert result.json()["correlation_id"]
        assert "Test outbox failure" not in result.content.decode()

    hold.refresh_from_db()
    assert hold.status == Hold.Status.HELD
    assert not Booking.objects.exists()
    assert not IdempotencyRecord.objects.exists()
    assert not AuditEvent.objects.filter(type="BOOKING_CONFIRMED").exists()
    assert not NotificationOutbox.objects.exists()
    assert confirm(client, hold.pk).status_code == 201


def test_client_cannot_read_confirm_or_cancel_other_customer_records(client, hold):
    outsider = browser(User.objects.create_user(email="foreign@example.invalid", name="Autre"))
    assert confirm(outsider, hold.pk).status_code == 404
    assert confirm(browser(), hold.pk).status_code == 403
    assert client.post(reverse("booking-confirm"), {"hold_id": str(hold.pk)}).status_code == 403
    booking_id = confirm(client, hold.pk).json()["id"]
    assert outsider.get(reverse("booking-detail", args=[booking_id])).status_code == 404
    assert outsider.get(reverse("booking-list")).json()["count"] == 0
    assert post(outsider, "booking-cancel", args=[booking_id]).status_code == 404
    assert (
        post(
            outsider, "manager-booking-cancel", {"reason": "Fermeture"}, args=[booking_id]
        ).status_code
        == 403
    )
    assert outsider.get(reverse("manager-audit")).status_code == 403


def test_manager_cancels_with_reason_and_can_read_audit(booking, clock):
    manager = User.objects.create_user(
        email="manager@example.invalid",
        name="Gestionnaire",
        role=User.Role.MANAGER,
    )
    staff = browser(manager)
    assert post(staff, "booking-cancel", args=[booking.pk]).status_code == 404
    assert post(staff, "manager-booking-cancel", args=[booking.pk]).status_code == 400
    assert (
        post(
            staff,
            "manager-booking-cancel",
            {"reason": "   "},
            args=[booking.pk],
        ).status_code
        == 400
    )
    response = post(
        staff,
        "manager-booking-cancel",
        {"reason": "Maintenance urgente"},
        args=[booking.pk],
    )
    assert response.status_code == 200
    assert response.json()["cancellation_reason"] == "Maintenance urgente"
    log = staff.get(
        reverse("manager-audit"),
        {
            "type": "BOOKING_CANCELLED",
            "resource_id": booking.slot.resource_id,
            "date": local_date(clock[0]).isoformat(),
        },
    )
    assert log.status_code == 200
    assert log.json()["count"] == 1
    event = log.json()["results"][0]
    assert event["actor_id"] == manager.pk
    assert event["booking_id"] == str(booking.pk)
    assert event["resource_id"] == str(booking.slot.resource_id)
    assert event["correlation_id"]
    assert "cancellation_reason" not in event
    assert post(staff, "manager-audit").status_code == 405


def test_cancellation_deadline_and_effective_completion_history(client, booking, slot, clock):
    clock[0] = slot.starts_at
    response = post(client, "booking-cancel", args=[booking.pk])
    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_NOT_CANCELLABLE"

    clock[0] = slot.ends_at
    detail = client.get(reverse("booking-detail", args=[booking.pk]))
    assert detail.json()["status"] == "COMPLETED"
    assert detail.json()["can_cancel"] is False
    filters = {"date": local_date(slot.starts_at).isoformat(), "status": "COMPLETED"}
    assert client.get(reverse("booking-list"), filters).json()["count"] == 1
    assert client.get(reverse("booking-list"), {"status": "CONFIRMED"}).json()["count"] == 0
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CONFIRMED


@pytest.mark.parametrize("status", ["CONFIRMED", "COMPLETED"])
def test_database_rejects_duplicate_active_booking_for_one_slot(booking, status):
    alternate_hold = Hold.objects.create(
        slot=booking.slot,
        user=booking.user,
        booking_session=booking.hold.booking_session,
        status=Hold.Status.CONSUMED,
        price_xaf=5000,
        created_at=booking.hold.created_at,
        expires_at=booking.hold.expires_at,
    )
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Booking.objects.create(
            reference="second-reference",
            slot=booking.slot,
            hold=alternate_hold,
            user=booking.user,
            status=status,
            price_xaf=5000,
            created_at=booking.created_at,
        )
    assert error.value.__cause__.diag.constraint_name == "booking_one_active_per_slot"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("keys", [("same", "same"), ("one", "other")])
def test_concurrent_confirmation_creates_one_booking_and_one_outbox(client, account, hold, keys):
    another = browser(account)
    responses = run_concurrently(
        [lambda: confirm(client, hold.pk, keys[0]), lambda: confirm(another, hold.pk, keys[1])]
    )
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert len({response.json()["reference"] for response in responses}) == 1
    assert Booking.objects.count() == NotificationOutbox.objects.count() == 1
    assert IdempotencyRecord.objects.count() == len(set(keys))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("remaining_us", [0, 1])
def test_confirmation_and_expiry_share_the_exact_boundary(client, hold, clock, remaining_us):
    clock[0] = hold.expires_at - timedelta(microseconds=remaining_us)
    result, expired_by_worker = run_concurrently([lambda: confirm(client, hold.pk), expire_holds])
    hold.refresh_from_db()
    if remaining_us:
        assert result.status_code == 201
        assert expired_by_worker == 0
        assert Booking.objects.filter(hold=hold).count() == 1
        assert hold.status == Hold.Status.CONSUMED
    else:
        assert result.status_code == 410
        assert expired_by_worker in (0, 1)
        assert not Booking.objects.exists()
        assert hold.status == Hold.Status.EXPIRED
        assert AuditEvent.objects.filter(type="HOLD_EXPIRED", slot_id=hold.slot_id).count() == 1


@pytest.mark.django_db(transaction=True)
def test_cancellation_racing_reallocation_keeps_consistent_state(client, booking, slot):
    next_client = browser()
    cancellation, attempt = run_concurrently(
        [
            lambda: post(client, "booking-cancel", args=[booking.pk]),
            lambda: request_hold(next_client, slot),
        ]
    )
    assert cancellation.status_code == 200
    assert attempt.status_code in (201, 409)
    if attempt.status_code == 409:
        assert attempt.json()["code"] == "SLOT_UNAVAILABLE"
        assert request_hold(next_client, slot).status_code == 201
    assert Booking.objects.get(pk=booking.pk).status == Booking.Status.CANCELLED
    assert Hold.objects.filter(slot=slot, status=Hold.Status.HELD).count() == 1
