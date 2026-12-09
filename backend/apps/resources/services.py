from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .calendar import BOOKING_HORIZON_DAYS, local_date, local_hour
from .models import SLOT_DURATION, Resource, Slot


def generate_slots(*, days=BOOKING_HORIZON_DAYS):
    if not 1 <= days <= BOOKING_HORIZON_DAYS:
        raise ValueError(f"days must be between 1 and {BOOKING_HORIZON_DAYS}")

    resource_ids = list(
        Resource.objects.filter(is_active=True, lab_run_id=None)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    return sum(_generate_resource_slots(resource_id, days) for resource_id in resource_ids)


@transaction.atomic
def _generate_resource_slots(resource_id, days):
    resource = (
        Resource.objects.select_for_update(no_key=True)
        .filter(id=resource_id, is_active=True)
        .first()
    )
    if resource is None:
        return 0

    return generate_resource_slots(resource, timezone.now(), days=days)


def generate_resource_slots(resource, now, *, days=BOOKING_HORIZON_DAYS):
    if not resource.is_active:
        return 0
    first_day = local_date(now)
    until = local_hour(first_day + timedelta(days=days))
    schedules = {schedule.weekday: schedule for schedule in resource.weekly_schedule.all()}
    existing_starts = set(
        resource.slots.filter(starts_at__gte=now, starts_at__lt=until).values_list(
            "starts_at", flat=True
        )
    )

    slots = []
    for offset in range(days):
        day = first_day + timedelta(days=offset)
        schedule = schedules.get(day.weekday())
        if schedule is None:
            continue
        for hour in range(schedule.start_hour, schedule.end_hour):
            start = local_hour(day, hour)
            if start >= now and start not in existing_starts:
                slots.append(
                    Slot(resource=resource, starts_at=start, ends_at=start + SLOT_DURATION)
                )
    Slot.objects.bulk_create(slots)
    return len(slots)
