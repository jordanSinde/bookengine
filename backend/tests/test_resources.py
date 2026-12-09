from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import StringIO
from threading import Barrier

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connections, transaction
from django.urls import reverse
from django.utils import timezone

from apps.resources.calendar import local_date, local_hour
from apps.resources.models import Resource, Slot, WeeklySchedule
from apps.resources.services import generate_slots


@pytest.fixture
def now(monkeypatch):
    instant = datetime(2027, 1, 3, 23, 45, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: instant)
    return instant


@pytest.fixture
def resource_factory():
    def create(slug="atelier", **overrides):
        fields = {
            "name": slug,
            "slug": slug,
            "type": Resource.Type.MEETING_ROOM,
            "location": "Douala",
            "capacity": 8,
            "price_xaf": 5000,
            "equipment": ["wifi", "ecran"],
        }
        return Resource.objects.create(**(fields | overrides))

    return create


def add_slot(resource, day, hour, *, is_open=True):
    start = local_hour(day, hour)
    return Slot.objects.create(
        resource=resource, starts_at=start, ends_at=start + timedelta(hours=1), is_open=is_open
    )


@pytest.mark.django_db
def test_generation_uses_local_days_and_preserves_existing_slots(resource_factory, now):
    resource = resource_factory()
    inactive = resource_factory("inactive", is_active=False)
    day = local_date(now)
    for venue in (resource, inactive):
        WeeklySchedule.objects.create(
            resource=venue, weekday=day.weekday(), start_hour=0, end_hour=3
        )
    closed = add_slot(resource, day, 1, is_open=False)

    result = StringIO()
    call_command("generate_slots", days=2, stdout=result)
    assert result.getvalue().strip() == "Created 1 slots."
    assert list(resource.slots.values_list("starts_at", flat=True)) == [
        datetime(2027, 1, 4, 0, tzinfo=UTC),
        datetime(2027, 1, 4, 1, tzinfo=UTC),
    ]
    assert not inactive.slots.exists()
    assert generate_slots(days=2) == 0
    closed.refresh_from_db()
    assert not closed.is_open
    with pytest.raises(CommandError):
        call_command("generate_slots", days=31)


@pytest.mark.django_db(transaction=True)
def test_concurrent_generation_inserts_each_slot_once(resource_factory, now):
    resource = resource_factory()
    WeeklySchedule.objects.create(
        resource=resource, weekday=local_date(now).weekday(), start_hour=8, end_hour=11
    )
    barrier = Barrier(2, timeout=10)

    def generate():
        try:
            barrier.wait()
            return generate_slots(days=1)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(generate) for _ in range(2)]
        assert sorted(attempt.result(timeout=15) for attempt in attempts) == [0, 3]
    assert resource.slots.count() == 3


@pytest.mark.django_db
@pytest.mark.parametrize(
    "offset,duration",
    [
        (timedelta(0), timedelta(hours=1)),
        (timedelta(minutes=30), timedelta(hours=1)),
        (timedelta(microseconds=1), timedelta(hours=1)),
        (timedelta(hours=2), timedelta(minutes=59)),
    ],
)
def test_database_rejects_duplicate_unaligned_and_wrong_duration_slots(
    resource_factory,
    now,
    offset,
    duration,
):
    resource = resource_factory()
    first = add_slot(resource, local_date(now), 8)
    start = first.starts_at + offset
    with pytest.raises(IntegrityError), transaction.atomic():
        Slot.objects.create(resource=resource, starts_at=start, ends_at=start + duration)
    assert resource.slots.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("overrides", [{"capacity": 0}, {"price_xaf": -1}, {"type": "OTHER"}])
def test_database_validates_resources(resource_factory, overrides):
    with pytest.raises(IntegrityError), transaction.atomic():
        resource_factory(**overrides)


@pytest.mark.django_db
@pytest.mark.parametrize("weekday,start,end", [(0, 9, 12), (7, 8, 9), (1, 8, 25), (1, 9, 9)])
def test_database_validates_weekly_schedules(resource_factory, weekday, start, end):
    resource = resource_factory()
    WeeklySchedule.objects.create(resource=resource, weekday=0, start_hour=8, end_hour=12)
    with pytest.raises(IntegrityError), transaction.atomic():
        WeeklySchedule.objects.create(
            resource=resource, weekday=weekday, start_hour=start, end_hour=end
        )


@pytest.mark.django_db
def test_catalog_filters_availability_equipment_and_capacity(client, resource_factory, now):
    day = local_date(now) + timedelta(days=1)
    matching = resource_factory("match")
    candidates = [
        resource_factory("capacity", capacity=5),
        resource_factory("type", type=Resource.Type.SPORTS_FIELD),
        resource_factory("equipment", equipment=["wifi"]),
        resource_factory("price", price_xaf=7500),
        resource_factory("inactive", is_active=False),
        matching,
    ]
    for resource in candidates:
        add_slot(resource, day, 8)
    add_slot(resource_factory("closed"), day, 8, is_open=False)
    add_slot(resource_factory("later"), day, 9)
    add_slot(resource_factory("different-date"), day + timedelta(days=1), 8)
    resource_factory("no-slots")

    response = client.get(
        reverse("resource-list"),
        {
            "date": day.isoformat(),
            "start": "08:00",
            "capacity": 6,
            "type": "MEETING_ROOM",
            "equipment": ["wifi", "ecran"],
            "min_price": 3000,
            "max_price": 5000,
        },
    )
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["results"]] == [str(matching.pk)]


@pytest.mark.django_db
def test_catalog_range_sort_pagination_and_local_midnight(client, resource_factory, now):
    day = local_date(now)
    low = resource_factory("low", price_xaf=1000)
    high = resource_factory("high", price_xaf=2000)
    add_slot(high, day, 1)
    add_slot(low, day, 2)
    add_slot(resource_factory("excluded", price_xaf=3000), day, 3)
    response = client.get(
        reverse("resource-list"),
        {
            "date": day.isoformat(),
            "start": "01:00",
            "end": "03:00",
            "sort": "-price_xaf",
            "page_size": 1,
        },
    )
    assert response.status_code == 200
    page = response.json()
    assert page["count"] == 2
    assert page["results"][0]["id"] == str(high.pk)
    assert client.get(page["next"]).json()["results"][0]["id"] == str(low.pk)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "criteria",
    [
        {"capacity": 0},
        {"min_price": -1},
        {"min_price": 100, "max_price": 50},
        {"date": "2027-01-03"},
        {"date": "2027-02-03"},
        {"start": "08:00"},
        {"date": "2027-01-04", "start": "08:30"},
        {"date": "2027-01-04", "end": "10:00"},
    ],
)
def test_catalog_rejects_invalid_criteria(client, now, criteria):
    response = client.get(reverse("resource-list"), criteria)
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_INPUT"


@pytest.mark.django_db
def test_resource_detail_and_slot_state(client, resource_factory, now):
    resource = resource_factory()
    day = local_date(now)
    WeeklySchedule.objects.create(resource=resource, weekday=0, start_hour=0, end_hour=3)
    image = resource.images.create(path="rooms/atelier.webp", alt="Salle de réunion")
    add_slot(resource, day, 0)
    add_slot(resource, day, 1)
    add_slot(resource, day, 2, is_open=False)
    args = [resource.pk]

    detail = client.get(reverse("resource-detail", args=args)).json()
    assert detail["weekly_schedule"] == [{"weekday": 0, "start_hour": 0, "end_hour": 3}]
    assert detail["images"][0]["path"] == image.path

    response = client.get(reverse("resource-slots", args=args), {"date": day.isoformat()})
    assert response.status_code == 200
    body = response.json()
    assert body["server_now"] == now.isoformat().replace("+00:00", "Z")
    assert [slot["state"] for slot in body["slots"]] == ["UNAVAILABLE", "AVAILABLE", "UNAVAILABLE"]
    assert body["slots"][0]["starts_at"] == "2027-01-03T23:00:00Z"
    assert body["slots"][1]["price_xaf"] == 5000
    assert body["slots"][1]["is_mine"] is False

    resource.is_active = False
    resource.save(update_fields=["is_active"])
    assert client.get(reverse("resource-detail", args=args)).status_code == 404
    assert (
        client.get(reverse("resource-slots", args=args), {"date": day.isoformat()}).status_code
        == 404
    )


@pytest.mark.django_db
def test_catalog_and_calendar_agree_at_minimum_lead_time(client, resource_factory, monkeypatch):
    resource = resource_factory()
    day = datetime(2027, 1, 4).date()
    start = add_slot(resource, day, 9).starts_at
    query = {"date": day.isoformat()}
    minimum_lead = timedelta(minutes=5)

    for remaining, expected_count, expected_state in [
        (minimum_lead, 1, "AVAILABLE"),
        (minimum_lead - timedelta(microseconds=1), 0, "UNAVAILABLE"),
    ]:
        monkeypatch.setattr(timezone, "now", lambda: start - remaining)
        assert client.get(reverse("resource-list"), query).json()["count"] == expected_count
        response = client.get(reverse("resource-slots", args=[resource.pk]), query)
        assert response.json()["slots"][0]["state"] == expected_state
