from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.db import connections, transaction
from django.urls import reverse

from apps.accounts.models import DEMO_MANAGER_EMAIL, User
from apps.audit.models import AuditEvent
from apps.bookings.models import BookingSession
from apps.lab import runner
from apps.lab.fixtures import create_fixture
from apps.notifications.services import claim_notification
from apps.resources.calendar import local_date
from apps.resources.models import Resource, Slot
from tests.test_manager import browser, write

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def demo(settings):
    settings.DEBUG = True
    settings.ENABLE_LAB = True
    manager = User.objects.create_user(DEMO_MANAGER_EMAIL, name="Démo", role=User.Role.MANAGER)
    return browser(manager)


def test_lab_requires_flag_loopback_demo_manager_and_csrf(demo, settings):
    route = reverse("lab-runs")
    assert demo.get(route).status_code == 200
    assert demo.get(route, REMOTE_ADDR="192.0.2.2").status_code == 404
    assert browser().get(route).status_code == 403
    manager = User.objects.create_user(
        "other@bookengine.invalid", name="Autre", role=User.Role.MANAGER
    )
    assert browser(manager).get(route).status_code == 403
    assert demo.post(route, {"scenario": "last_slot"}, format="json").status_code == 403
    settings.DEBUG = False
    assert demo.get(route).status_code == 404
    settings.DEBUG = True
    settings.ENABLE_LAB = False
    assert demo.get(route).status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"scenario": "other"},
        {"scenario": "last_slot", "participants": 101},
        {"scenario": "last_slot", "participants": 1},
        {"scenario": "last_slot", "participants": True},
        {"scenario": "last_slot", "participants": "10"},
        {"scenario": "last_slot", "target": "ignored"},
        {"scenario": "expiration", "participants": 3},
    ],
)
def test_lab_input_is_bounded(demo, payload):
    assert write(demo, "post", "lab-runs", payload).status_code == 400
    assert not Resource.objects.filter(lab_run_id__isnull=False).exists()


@pytest.mark.parametrize(
    ("scenario", "participants", "requests", "conflicts"),
    [
        ("last_slot", 100, 101, 99),
        ("double_confirmation", 12, 13, 0),
        ("expiration", 2, 4, 1),
        ("cancellation", 2, 5, 0),
    ],
)
def test_real_postgresql_scenarios(demo, scenario, participants, requests, conflicts):
    response = write(demo, "post", "lab-runs", {"scenario": scenario, "participants": participants})
    assert response.status_code == 200, response.json()
    result = response.json()
    assert result["status"] == "passed", result["checks"]
    assert result["request_count"] == len(result["attempts"]) == requests
    assert result["counts"] == {"success": requests - conflicts, "conflict": conflicts, "error": 0}
    assert result["active_allocations"] == 1
    assert all(row["passed"] for row in result["checks"])
    assert 0 <= result["p50_ms"] <= result["p95_ms"]
    assert 1 <= result["peak_concurrency"] <= result["max_wave_size"] <= runner.MAX_WORKERS
    if scenario in {"last_slot", "double_confirmation"}:
        assert result["max_wave_size"] == min(participants, runner.MAX_WORKERS)
        assert result["peak_concurrency"] > 1
    assert not Resource.objects.filter(lab_run_id__isnull=False).exists()
    assert not BookingSession.objects.filter(lab_run_id__isnull=False).exists()
    assert not User.objects.filter(email__startswith="lab-").exists()
    assert not AuditEvent.objects.exists()


def test_lab_fixtures_are_hidden_even_while_they_exist(demo):
    run_id = uuid4()
    slot_id, (principal,) = create_fixture(run_id, 1)
    slot = Slot.objects.get(pk=slot_id)
    _, hold = runner.hold_slot(principal, slot_id)
    _, booking = runner.confirm(principal, hold.pk, "isolation")
    resource = str(slot.resource_id)
    date = local_date(slot.starts_at).isoformat()
    for path in [
        f"resources/{resource}/",
        f"resources/{resource}/slots/?date={date}",
        f"manager/resources/{resource}/",
        f"manager/bookings/{booking.pk}/",
        f"bookings/{booking.pk}/",
        f"holds/{hold.pk}/",
    ]:
        assert demo.get(f"/api/v1/{path}").status_code == 404, path
    token = demo.cookies["csrftoken"].value
    for path, payload in [
        ("holds/", {"slot_id": str(slot_id)}),
        (f"manager/slots/{slot_id}/close/", {}),
        (f"manager/bookings/{booking.pk}/cancel/", {"reason": "Test isolation"}),
    ]:
        assert (
            demo.post(f"/api/v1/{path}", payload, format="json", HTTP_X_CSRFTOKEN=token).status_code
            == 404
        ), path
    for path in [
        "resources/",
        "manager/resources/",
        f"manager/audit/?resource_id={resource}",
        f"manager/bookings/?resource_id={resource}",
    ]:
        assert demo.get(f"/api/v1/{path}").json()["count"] == 0, path
    assert demo.get(f"/api/v1/manager/calendar/?resource_id={resource}").json()["resources"] == []
    assert claim_notification() is None
    ordinary = Resource.objects.create(
        slug="hors-lab",
        name="Hors labo",
        type=Resource.Type.MEETING_ROOM,
        capacity=1,
        price_xaf=0,
    )
    call_command("cleanup_lab")
    assert Resource.objects.get().pk == ordinary.pk


def test_lab_advisory_lock_is_global_and_cleanup_respects_it(demo):
    acquired, finished = Event(), Event()

    def hold_global_lock():
        try:
            with runner.exclusive_run():
                acquired.set()
                assert finished.wait(5)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(hold_global_lock)
        try:
            assert acquired.wait(5)
            response = write(demo, "post", "lab-runs", {"scenario": "last_slot"})
            assert response.status_code == 409
            assert response.json()["code"] == "LAB_BUSY"
            with pytest.raises(runner.BookingError):
                runner.clean_abandoned_fixtures()
        finally:
            finished.set()
        task.result()
    assert (
        write(demo, "post", "lab-runs", {"scenario": "last_slot", "participants": 2}).json()[
            "status"
        ]
        == "passed"
    )


def test_lab_timeout_reports_incomplete_run_and_releases_fixture(demo, monkeypatch):
    monkeypatch.setattr(runner, "RUN_SECONDS", 0)
    result = write(demo, "post", "lab-runs", {"scenario": "last_slot"}).json()
    assert result["status"] == "timeout"
    assert result["request_count"] == 0
    assert not Resource.objects.filter(lab_run_id__isnull=False).exists()


def test_deadline_aborts_an_incomplete_database_operation():
    run = runner.Run(uuid4(), "last_slot", 2)

    def interrupted_operation():
        with transaction.atomic():
            Resource.objects.create(
                lab_run_id=run.id,
                slug="timeout-lab",
                name="Timeout",
                type=Resource.Type.MEETING_ROOM,
                capacity=1,
                price_xaf=0,
            )
            run.deadline = 0
            Resource.objects.exists()

    attempt, value = run.measure(1, "hold", interrupted_operation)
    assert attempt.code == "LAB_TIMEOUT"
    assert attempt.start is not None
    assert value is None
    assert not Resource.objects.filter(lab_run_id=run.id).exists()
