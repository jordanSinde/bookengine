from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import StringIO
from threading import Event
from uuid import uuid4

import pytest
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.management import call_command
from django.db import IntegrityError, connection, connections, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import BookingSession, Hold
from apps.bookings.services import expire_holds
from apps.resources.calendar import local_date
from apps.resources.models import Resource, Slot
from tests.concurrency import run_concurrently

PASSWORD = "Venues-Passphrase!827"
pytestmark = pytest.mark.django_db


@pytest.fixture
def clock(monkeypatch):
    clock = [datetime(2027, 1, 4, 8, 0, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    return clock


@pytest.fixture
def venue(clock):
    return Resource.objects.create(
        name="Salle d’essai",
        slug="salle-essai",
        type=Resource.Type.MEETING_ROOM,
        location="Douala",
        capacity=8,
        price_xaf=5000,
    )


def add_slot(venue, start, *, is_open=True):
    return Slot.objects.create(
        resource=venue,
        starts_at=start,
        ends_at=start + timedelta(hours=1),
        is_open=is_open,
    )


@pytest.fixture
def slot(clock, venue):
    return add_slot(venue, clock[0] + timedelta(hours=1))


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def browser():
    client = APIClient(enforce_csrf_checks=True)
    assert client.get(reverse("auth-csrf")).status_code == 200
    return client


def post(client, route, data=None, *, args=None):
    return client.post(
        reverse(route, args=args),
        data or {},
        format="json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


def create(client, slot, **fields):
    return post(client, "hold-create", {"slot_id": str(slot.pk), **fields})


def create_account():
    return User.objects.create_user(
        email="client@example.invalid",
        name="Client Test",
        password=PASSWORD,
    )


def sign_in(client, user):
    return post(client, "auth-login", {"email": user.email, "password": PASSWORD})


def test_retry_preserves_deadline_and_price_then_cancel_releases(slot, clock):
    first_client = browser()
    other_client = browser()
    first = create(first_client, slot, capacity=3, price_xaf=1)
    assert first.status_code == 201
    payload = first.json()
    expires_at = clock[0] + timedelta(minutes=5)
    assert Hold.objects.get().expires_at == expires_at
    assert payload["price_xaf"] == 5000
    assert payload["status"] == "HELD"
    assert payload["resource_id"] == str(slot.resource_id)
    assert payload["slot_id"] == str(slot.pk)

    Resource.objects.filter(pk=slot.resource_id).update(price_xaf=7200)
    clock[0] += timedelta(seconds=10)
    replay = create(first_client, slot)
    assert replay.status_code == 200
    assert replay.json()["id"] == payload["id"]
    assert replay.json()["expires_at"] == payload["expires_at"]
    assert replay.json()["price_xaf"] == 5000
    assert replay.json()["server_now"] != payload["server_now"]

    conflict = create(other_client, slot)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "SLOT_UNAVAILABLE"
    assert "hold_id" not in conflict.json()
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_CREATED).count() == 1
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_CONFLICT).count() == 1

    for _ in range(2):
        cancelled = post(first_client, "hold-cancel", args=[payload["id"]])
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_CANCELLED).count() == 1
    replacement = create(other_client, slot)
    assert replacement.status_code == 201
    assert replacement.json()["price_xaf"] == 7200
    assert replacement.json()["id"] != payload["id"]


def test_same_owner_must_release_before_choosing_another_slot(slot, venue):
    client = browser()
    original_id = create(client, slot).json()["id"]
    different = add_slot(venue, slot.starts_at + timedelta(hours=1))
    response = create(client, different)
    assert response.status_code == 409
    assert response.json()["code"] == "HOLD_ALREADY_ACTIVE"
    assert response.json()["hold_id"] == original_id
    assert not different.holds.exists()


def test_calendar_and_catalog_observe_logical_expiry_without_worker(slot, clock):
    owner = browser()
    other = browser()
    hold = create(owner, slot).json()
    query = {"date": local_date(slot.starts_at).isoformat()}
    url = reverse("resource-slots", args=[slot.resource_id])

    own_slot = owner.get(url, query).json()["slots"][0]
    assert own_slot["state"] == "HELD"
    assert own_slot["is_mine"] is True
    foreign_slot = other.get(url, query).json()["slots"][0]
    assert foreign_slot["state"] == "HELD"
    assert foreign_slot["is_mine"] is False
    assert other.get(reverse("resource-list"), query).json()["count"] == 0

    clock[0] += timedelta(minutes=5)
    assert owner.get(reverse("hold-current")).json()["hold"] is None
    assert owner.get(reverse("hold-detail", args=[hold["id"]])).json()["status"] == "EXPIRED"
    assert Hold.objects.get(pk=hold["id"]).status == Hold.Status.HELD
    assert other.get(url, query).json()["slots"][0]["state"] == "AVAILABLE"
    assert other.get(reverse("resource-list"), query).json()["count"] == 1

    replacement = create(other, slot)
    assert replacement.status_code == 201
    assert Hold.objects.get(pk=hold["id"]).status == Hold.Status.EXPIRED
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_EXPIRED).count() == 1


def test_conflict_after_cleanup_preserves_expiration(slot, clock, venue):
    session = browser()
    response = create(session, slot)
    clock[0] += timedelta(minutes=5)
    closed = add_slot(venue, slot.starts_at + timedelta(hours=1), is_open=False)

    response_after_expiry = create(session, closed)
    assert response_after_expiry.status_code == 409
    assert response_after_expiry.json()["code"] == "SLOT_UNAVAILABLE"
    assert Hold.objects.get(pk=response.json()["id"]).status == Hold.Status.EXPIRED


def test_current_and_detail_do_not_disclose_foreign_holds(slot):
    owner = browser()
    intruder = browser()
    hold_id = create(owner, slot).json()["id"]
    assert intruder.get(reverse("hold-current")).json()["hold"] is None
    missing = intruder.get(reverse("hold-detail", args=[uuid4()])).json()
    response = intruder.get(reverse("hold-detail", args=[hold_id]))
    assert response.status_code == 404
    assert response.json() == missing
    assert post(intruder, "hold-cancel", args=[hold_id]).status_code == 404
    assert Hold.objects.get(pk=hold_id).status == Hold.Status.HELD


@pytest.mark.parametrize("operation", ["auth-login", "auth-register"])
def test_anonymous_hold_moves_to_account_with_session_rotation(slot, operation):
    client = browser()
    old_cookie = client.cookies["sessionid"].value
    held = create(client, slot).json()
    account_data = {"email": "client@example.invalid", "password": PASSWORD}
    if operation == "auth-login":
        create_account()
    else:
        account_data["name"] = "Client Test"
    response = post(client, operation, account_data)
    assert response.status_code == (200 if operation == "auth-login" else 201)
    assert response.json()["hold_transfer"] == {"status": "ATTACHED", "hold_id": held["id"]}
    hold = Hold.objects.get(pk=held["id"])
    assert hold.user_id == response.json()["id"]
    assert not Session.objects.filter(session_key=old_cookie).exists()
    assert client.cookies["sessionid"].value != old_cookie
    assert client.get(reverse("hold-current")).json()["hold"]["expires_at"] == held["expires_at"]

    previous_cookie = APIClient()
    previous_cookie.cookies["sessionid"] = old_cookie
    assert previous_cookie.get(reverse("hold-detail", args=[held["id"]])).status_code == 403
    previous_cookie.get(reverse("auth-csrf"))
    assert previous_cookie.get(reverse("hold-detail", args=[held["id"]])).status_code == 404


def test_login_preserves_existing_account_hold_and_releases_anonymous_slot(slot, venue):
    user = create_account()
    signed_in = browser()
    assert sign_in(signed_in, user).status_code == 200
    account_hold = create(signed_in, slot).json()
    anonymous = browser()
    other_slot = add_slot(venue, slot.starts_at + timedelta(hours=1))
    anonymous_hold = create(anonymous, other_slot).json()

    response = sign_in(anonymous, user)
    assert response.status_code == 200
    assert response.json()["hold_transfer"] == {
        "status": "ACCOUNT_HOLD_KEPT",
        "hold_id": account_hold["id"],
    }
    assert Hold.objects.get(pk=anonymous_hold["id"]).status == Hold.Status.CANCELLED
    assert anonymous.get(reverse("hold-current")).json()["hold"]["id"] == account_hold["id"]
    assert create(browser(), other_slot).status_code == 201


def test_switching_accounts_and_logout_keep_hold_private(slot):
    user = create_account()
    another = User.objects.create_user(
        email="other@example.invalid",
        name="Autre Compte",
        password=PASSWORD,
    )
    client = browser()
    assert sign_in(client, user).status_code == 200
    held = create(client, slot).json()
    response = sign_in(client, another)
    assert response.status_code == 200
    assert "hold_transfer" not in response.json()
    assert client.get(reverse("hold-detail", args=[held["id"]])).status_code == 404
    assert client.get(reverse("hold-current")).json()["hold"] is None
    assert post(client, "auth-logout").status_code == 204
    assert client.get(reverse("hold-current")).status_code == 403
    assert sign_in(browser(), user).status_code == 200
    assert Hold.objects.get(pk=held["id"]).user_id == user.pk


def test_expired_anonymous_hold_is_not_transferred(slot, clock):
    user = create_account()
    client = browser()
    held = create(client, slot).json()
    clock[0] += timedelta(minutes=5)
    response = sign_in(client, user)
    assert response.status_code == 200
    assert "hold_transfer" not in response.json()
    assert client.get(reverse("hold-current")).json()["hold"] is None
    hold = Hold.objects.get(pk=held["id"])
    assert hold.status == Hold.Status.EXPIRED
    assert hold.user_id is None


def test_cancel_at_exact_expiry_persists_expired(slot, clock):
    owner = browser()
    hold_id = create(owner, slot).json()["id"]
    clock[0] += timedelta(minutes=5)
    response = post(owner, "hold-cancel", args=[hold_id])
    assert response.status_code == 410
    assert response.json()["code"] == "HOLD_EXPIRED"
    assert Hold.objects.get(pk=hold_id).status == Hold.Status.EXPIRED


def test_expiration_command_uses_bounded_batches_and_preserves_live_holds(slot, clock, venue):
    expired = create(browser(), slot).json()["id"]
    another_slot = add_slot(venue, slot.starts_at + timedelta(hours=1))
    expired_later = create(browser(), another_slot).json()["id"]
    clock[0] += timedelta(minutes=5)
    third_slot = add_slot(venue, slot.starts_at + timedelta(hours=2))
    active = create(browser(), third_slot).json()["id"]

    output = StringIO()
    call_command("expire_holds", batch_size=1, stdout=output)
    assert output.getvalue().strip() == "Expired 1 holds."
    assert (
        Hold.objects.filter(pk__in=[expired, expired_later], status=Hold.Status.EXPIRED).count()
        == 1
    )
    assert expire_holds(batch_size=1) == 1
    assert (
        Hold.objects.filter(pk__in=[expired, expired_later], status=Hold.Status.EXPIRED).count()
        == 2
    )
    assert Hold.objects.get(pk=active).status == Hold.Status.HELD


def test_hold_mutations_require_bootstrap_and_csrf(slot):
    client = APIClient(enforce_csrf_checks=True)
    assert client.get(reverse("hold-current")).status_code == 403
    # A CSRF cookie alone does not establish a booking session.
    initialized = browser()
    client.cookies["csrftoken"] = initialized.cookies["csrftoken"].value
    response = create(client, slot)
    assert response.status_code == 403
    assert response.json()["code"] == "SESSION_REQUIRED"

    no_csrf = initialized.post(reverse("hold-create"), {"slot_id": str(slot.pk)}, format="json")
    assert no_csrf.status_code == 403
    assert not Hold.objects.exists()
    hold = create(initialized, slot).json()
    result = initialized.post(reverse("hold-cancel", args=[hold["id"]]))
    assert result.status_code == 403
    assert Hold.objects.get(pk=hold["id"]).status == Hold.Status.HELD


def test_hold_validation_and_horizon(slot, venue, clock):
    client = browser()
    assert create(client, slot, capacity=0).status_code == 400
    assert create(client, slot, capacity=venue.capacity + 1).json()["code"] == "INVALID_INPUT"
    out_of_range = add_slot(venue, slot.starts_at + timedelta(days=30))
    assert create(client, out_of_range).json()["code"] == "SLOT_UNAVAILABLE"
    near = add_slot(venue, clock[0])
    assert create(client, near).json()["code"] == "SLOT_UNAVAILABLE"
    Resource.objects.filter(pk=venue.pk).update(is_active=False)
    assert create(client, slot).json()["code"] == "SLOT_UNAVAILABLE"
    assert not Hold.objects.exists()


@pytest.mark.parametrize("constraint", ["slot", "booking_session", "user"])
def test_sql_constraints_reject_duplicate_physical_held_rows(slot, venue, constraint):
    user = create_account()
    owner_client = browser()
    assert sign_in(owner_client, user).status_code == 200
    create(owner_client, slot)
    initial = Hold.objects.get()
    other_client = browser()
    assert sign_in(other_client, user).status_code == 200
    other_slot = add_slot(venue, slot.starts_at + timedelta(hours=1))
    other_session = (
        BookingSession.objects.filter(user=user).exclude(pk=initial.booking_session_id).get()
    )
    fields = {
        "slot": other_slot,
        "booking_session": other_session,
        "user": None,
        "status": Hold.Status.HELD,
        "created_at": initial.created_at,
        "expires_at": initial.expires_at,
        "price_xaf": initial.price_xaf,
    }
    fields[constraint] = getattr(initial, constraint)
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Hold.objects.create(**fields)
    names = {
        "slot": "hold_one_held_per_slot",
        "booking_session": "hold_one_held_per_session",
        "user": "hold_one_held_per_account",
    }
    assert error.value.__cause__.diag.constraint_name == names[constraint]


def clone_browser(client):
    clone = APIClient(enforce_csrf_checks=True)
    for name, cookie in client.cookies.items():
        clone.cookies[name] = cookie.value
    return clone


@pytest.mark.django_db(transaction=True)
def test_twenty_concurrent_sessions_get_one_hold_and_nineteen_conflicts(slot):
    clients = [browser() for _ in range(20)]
    responses = run_concurrently([lambda client=client: create(client, slot) for client in clients])

    assert sorted(response.status_code for response in responses) == [201, *([409] * 19)]
    assert {response.json()["code"] for response in responses if response.status_code == 409} == {
        "SLOT_UNAVAILABLE"
    }
    assert slot.holds.filter(status=Hold.Status.HELD).count() == 1
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_CREATED).count() == 1
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_CONFLICT).count() == 19


@pytest.mark.django_db(transaction=True)
def test_concurrent_replays_in_same_session_return_the_same_hold(slot):
    client = browser()
    second = clone_browser(client)
    first, replay = run_concurrently([lambda: create(client, slot), lambda: create(second, slot)])

    assert sorted([first.status_code, replay.status_code]) == [200, 201]
    assert first.json()["id"] == replay.json()["id"]
    assert first.json()["expires_at"] == replay.json()["expires_at"]
    assert slot.holds.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_sessions_for_one_account_cannot_hold_slots_on_two_resources(slot):
    another_venue = Resource.objects.create(
        name="Autre salle",
        slug="autre-salle",
        type=Resource.Type.MEETING_ROOM,
        location="Douala",
        capacity=8,
        price_xaf=7000,
    )
    other_slot = add_slot(another_venue, slot.starts_at)
    user = create_account()
    first, second = browser(), browser()
    assert sign_in(first, user).status_code == 200
    assert sign_in(second, user).status_code == 200

    responses = run_concurrently([lambda: create(first, slot), lambda: create(second, other_slot)])
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response.json() for response in responses if response.status_code == 201)
    conflict = next(response.json() for response in responses if response.status_code == 409)
    assert conflict["code"] == "HOLD_ALREADY_ACTIVE"
    assert conflict["hold_id"] == winner["id"]
    assert Hold.objects.filter(user=user, status=Hold.Status.HELD).count() == 1
    assert second.get(reverse("hold-current")).json()["hold"]["id"] == winner["id"]


@pytest.mark.django_db(transaction=True)
def test_distinct_anonymous_sessions_can_hold_distinct_slots(slot, venue):
    other_slot = add_slot(venue, slot.starts_at + timedelta(hours=1))
    first, second = browser(), browser()
    responses = run_concurrently([lambda: create(first, slot), lambda: create(second, other_slot)])
    assert [response.status_code for response in responses] == [201, 201]
    assert Hold.objects.filter(status=Hold.Status.HELD).count() == 2


@pytest.mark.django_db(transaction=True)
def test_login_racing_a_hold_cannot_leave_an_active_hold_on_old_session(slot):
    user = create_account()
    client = browser()
    old_browser = clone_browser(client)
    allocation, login = run_concurrently(
        [lambda: create(old_browser, slot), lambda: sign_in(client, user)]
    )
    assert login.status_code == 200
    assert allocation.status_code in (201, 403)
    holds = Hold.objects.filter(status=Hold.Status.HELD)
    assert not holds.filter(user__isnull=True).exists()
    if allocation.status_code == 201:
        assert holds.get().user_id == user.pk
        assert login.json()["hold_transfer"]["hold_id"] == allocation.json()["id"]
    else:
        assert not holds.exists()


@pytest.mark.django_db(transaction=True)
def test_expiration_worker_racing_reclaim_leaves_one_active_hold(slot, clock):
    user = create_account()
    client = browser()
    assert sign_in(client, user).status_code == 200
    previous_id = create(client, slot).json()["id"]
    clock[0] += timedelta(minutes=5)

    expired_by_worker, response = run_concurrently([expire_holds, lambda: create(client, slot)])
    assert expired_by_worker in (0, 1)
    assert response.status_code == 201
    assert Hold.objects.get(pk=previous_id).status == Hold.Status.EXPIRED
    assert Hold.objects.filter(slot=slot, status=Hold.Status.HELD).count() == 1
    assert AuditEvent.objects.filter(type=AuditEvent.Type.HOLD_EXPIRED).count() == 1


def test_hold_creation_rolls_back_when_audit_cannot_be_written(slot, monkeypatch):
    client = browser()

    def fail(**fields):
        raise RuntimeError("Test audit failure")

    with monkeypatch.context() as failure:
        failure.setattr(AuditEvent.objects, "create", fail)
        result = create(client, slot)
        assert result.status_code == 500
        assert result.json()["code"] == "INTERNAL_ERROR"
        assert result.json()["correlation_id"]
        assert "Test audit failure" not in result.content.decode()
    assert not slot.holds.exists()
    assert create(client, slot).status_code == 201


def test_anonymous_hold_creation_is_rate_limited(slot):
    client = browser()
    missing_slot = str(uuid4())
    for _ in range(30):
        assert post(client, "hold-create", {"slot_id": missing_slot}).status_code == 404
    response = create(client, slot)
    assert response.status_code == 429
    assert response.json()["code"] == "RATE_LIMITED"
    assert not slot.holds.exists()


@pytest.mark.django_db(transaction=True)
def test_retry_waiting_on_a_lock_rechecks_the_deadline(slot, clock):
    client = browser()
    old = create(client, slot).json()
    waiting = Event()

    def track_resource_lock(execute, sql, params, many, context):
        if 'FROM "resources_resource"' in sql and "FOR NO KEY UPDATE" in sql:
            waiting.set()
        return execute(sql, params, many, context)

    def retry():
        try:
            with connection.execute_wrapper(track_resource_lock):
                return create(client, slot)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Resource.objects.select_for_update(no_key=True).get(pk=slot.resource_id)
            response = pool.submit(retry)
            assert waiting.wait(timeout=10)
            clock[0] += timedelta(minutes=5)
        result = response.result(timeout=10)
    assert result.status_code == 201
    assert result.json()["id"] != old["id"]
    assert Hold.objects.get(pk=old["id"]).status == Hold.Status.EXPIRED
