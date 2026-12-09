from datetime import UTC, datetime

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import Hold
from apps.resources.models import Resource
from tests.concurrency import run_concurrently

pytestmark = pytest.mark.django_db


@pytest.fixture
def now(monkeypatch):
    instant = datetime(2027, 1, 4, 6, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: instant)
    return instant


def browser(user=None):
    client = APIClient(enforce_csrf_checks=True)
    if user is not None:
        client.force_login(user)
    assert client.get(reverse("auth-csrf")).status_code == 200
    return client


@pytest.fixture
def manager(now):
    return browser(
        User.objects.create_user(
            "manager@example.invalid", name="Gestionnaire", role=User.Role.MANAGER
        )
    )


@pytest.fixture
def customer(now):
    return browser(User.objects.create_user("customer@example.invalid", name="Cliente"))


def write(client, method, route, payload=None, args=(), **headers):
    return getattr(client, method)(
        reverse(route, args=args),
        payload or {},
        format="json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        **headers,
    )


@pytest.fixture
def resource_data():
    return {
        "name": "Salle Démo",
        "slug": "salle-test",
        "type": "MEETING_ROOM",
        "description": "Salle de réunion.",
        "location": "Akwa",
        "capacity": 8,
        "price_xaf": 5000,
        "equipment": ["wifi"],
        "images": [{"path": "demo/meeting.jpg", "alt": "Illustration de la salle", "position": 0}],
    }


@pytest.fixture
def resource(manager, resource_data):
    created = write(manager, "post", "manager-resource-list", resource_data)
    assert created.status_code == 201, created.json()
    return Resource.objects.get(pk=created.json()["id"])


def schedule(client, resource, *, rows):
    return write(client, "put", "manager-schedule", {"weekly_schedule": rows}, [resource.pk])


@pytest.fixture
def slots(manager, resource):
    updated = schedule(manager, resource, rows=[{"weekday": 0, "start_hour": 8, "end_hour": 11}])
    assert updated.status_code == 200, updated.json()
    return list(resource.slots.all()[:3])


def request_hold(client, slot):
    return write(client, "post", "hold-create", {"slot_id": str(slot.pk)})


def confirm(client, hold_id):
    return write(
        client,
        "post",
        "booking-confirm",
        {"hold_id": hold_id},
        HTTP_IDEMPOTENCY_KEY="manager-checkout",
    )


def test_resource_creation_filters_csrf_and_local_assets(
    manager, customer, resource_data, resource
):
    assert manager.get(reverse("manager-resource-list")).json()["count"] == 1
    assert (
        manager.get(
            reverse("manager-resource-list"), {"search": "akwa", "is_active": "true"}
        ).json()["count"]
        == 1
    )
    assert (
        manager.get(reverse("manager-resource-list"), {"is_active": "false"}).json()["count"] == 0
    )
    assert (
        manager.post(reverse("manager-resource-list"), resource_data, format="json").status_code
        == 403
    )
    assert (
        write(
            customer, "patch", "manager-resource-detail", {"price_xaf": 20}, [resource.pk]
        ).status_code
        == 403
    )
    duplicate = write(manager, "post", "manager-resource-list", resource_data)
    assert duplicate.status_code == 400
    assert "slug" in duplicate.json()["fields"]
    images = [{"path": "../README.md", "alt": "Fichier", "position": 0}]
    assert (
        write(
            manager, "patch", "manager-resource-detail", {"images": images}, [resource.pk]
        ).status_code
        == 400
    )
    response = write(
        manager, "patch", "manager-resource-detail", {"is_active": False}, [resource.pk]
    )
    assert response.status_code == 200
    assert response.json()["images"][0]["path"] == "demo/meeting.jpg"
    assert (
        manager.get(reverse("manager-resource-list"), {"is_active": "false"}).json()["count"] == 1
    )
    assert customer.get(reverse("resource-detail", args=[resource.pk])).status_code == 404


def test_schedule_preserves_manual_closures_and_slot_identity(manager, customer, resource, slots):
    first, second, _ = slots
    assert write(manager, "post", "manager-slot-close", args=[first.pk]).status_code == 200
    narrowed = [{"weekday": 0, "start_hour": 10, "end_hour": 11}]
    assert schedule(manager, resource, rows=narrowed).status_code == 200
    second.refresh_from_db()
    assert second.is_open and not second.is_scheduled
    assert request_hold(customer, second).json()["code"] == "SLOT_UNAVAILABLE"
    assert write(manager, "post", "manager-slot-open", args=[second.pk]).status_code == 409

    expanded = [{"weekday": 0, "start_hour": 8, "end_hour": 11}]
    assert schedule(manager, resource, rows=expanded).status_code == 200
    response = schedule(manager, resource, rows=expanded)
    assert response.json()["slots_created"] == 0
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.is_scheduled and not first.is_open
    assert second.is_bookable
    assert (
        write(manager, "post", "manager-slot-open", args=[first.pk]).json()["state"] == "AVAILABLE"
    )


def test_schedule_and_deactivation_protect_existing_allocations(manager, customer, resource, slots):
    slot = slots[0]
    held = request_hold(customer, slot)
    assert held.status_code == 201
    for _ in range(2):
        changed = schedule(manager, resource, rows=[])
        assert changed.status_code == 409
        assert changed.json()["code"] == "SCHEDULE_HAS_ALLOCATIONS"
        deactivation = write(
            manager, "patch", "manager-resource-detail", {"is_active": False}, [resource.pk]
        )
        assert deactivation.status_code == 409
        assert deactivation.json()["code"] == "RESOURCE_HAS_ALLOCATIONS"
        assert write(manager, "post", "manager-slot-close", args=[slot.pk]).status_code == 409
        if Hold.objects.get(pk=held.json()["id"]).status == Hold.Status.HELD:
            assert confirm(customer, held.json()["id"]).status_code == 201
    resource.refresh_from_db()
    slot.refresh_from_db()
    assert resource.is_active and slot.is_bookable
    assert resource.weekly_schedule.count() == 1


def test_management_calendar_metrics_and_booking_filters(manager, customer, resource, slots):
    confirmed, closed, held = slots
    booking = confirm(customer, request_hold(customer, confirmed).json()["id"]).json()
    assert write(manager, "post", "manager-slot-close", args=[closed.pk]).status_code == 200
    assert request_hold(customer, held).status_code == 201
    assert request_hold(browser(), confirmed).status_code == 409
    filters = {"start_date": "2027-01-04", "end_date": "2027-01-04", "resource_id": resource.pk}

    calendar = manager.get(reverse("manager-calendar"), filters)
    assert calendar.status_code == 200, calendar.json()
    daily = calendar.json()["resources"][0]["slots"]
    assert [row["state"] for row in daily] == ["BOOKED", "CLOSED", "HELD"]
    assert daily[0]["booking_id"] == booking["id"]
    stats = manager.get(reverse("manager-stats"), filters).json()
    assert (
        stats["confirmed"]
        == stats["booking_conflicts"]
        == stats["occupied_slots"]
        == stats["active_resources"]
        == 1
    )
    assert stats["open_slots"] == 2
    assert stats["occupancy_rate"] == "50.00"
    assert (
        manager.get(
            reverse("manager-stats"),
            {**filters, "resource_id": "00000000-0000-0000-0000-000000000001"},
        ).json()["occupancy_rate"]
        is None
    )
    assert (
        manager.get(reverse("manager-calendar"), {**filters, "end_date": "2027-02-05"}).status_code
        == 400
    )

    matching = manager.get(
        reverse("manager-booking-list"),
        {
            "reference": booking["reference"][:10],
            "date": "2027-01-04",
            "client": "cliente",
            "resource_id": resource.pk,
            "status": "CONFIRMED",
        },
    )
    assert matching.status_code == 200
    assert matching.json()["count"] == 1
    detail = manager.get(reverse("manager-booking-detail", args=[booking["id"]])).json()
    assert detail["client_email"] == "customer@example.invalid"
    assert [event["type"] for event in detail["history"]] == ["BOOKING_CONFIRMED"]
    assert customer.get(reverse("manager-booking-detail", args=[booking["id"]])).status_code == 403
    assert AuditEvent.objects.filter(resource=resource, type=AuditEvent.Type.SLOT_CLOSED).exists()


@pytest.mark.django_db(transaction=True)
def test_closing_races_hold_without_closed_allocated_slot(manager, slots):
    slot = slots[0]
    anonymous = browser()
    closure, hold = run_concurrently(
        [
            lambda: write(manager, "post", "manager-slot-close", args=[slot.pk]),
            lambda: request_hold(anonymous, slot),
        ]
    )
    assert (closure.status_code, hold.status_code) in {(200, 409), (409, 201)}
    slot.refresh_from_db()
    assert slot.is_bookable == slot.holds.filter(status=Hold.Status.HELD).exists()


def test_api_unknown_paths_use_json(client):
    response = client.get("/api/v1/bookings/invalid-uuid/")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"
