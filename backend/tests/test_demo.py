from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.bookings.models import Booking, Hold
from apps.notifications.models import NotificationOutbox
from apps.resources.models import Resource, ResourceImage, Slot

pytestmark = pytest.mark.django_db


def test_seed_demo_can_be_repeated_without_resetting_records(settings, monkeypatch):
    now = datetime(2027, 3, 3, 8, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    settings.DEMO_PASSWORD = "Locale!Violet8Session"
    output = StringIO()
    call_command("seed_demo", stdout=output)
    assert output.getvalue().startswith("Created 3 accounts, 6 resources,")
    assert User.objects.filter(role=User.Role.MANAGER).count() == 1
    assert User.objects.filter(role=User.Role.CLIENT).count() == 2
    assert Resource.objects.count() == ResourceImage.objects.count() == 6
    assert Booking.objects.filter(status="COMPLETED", slot__ends_at__lt=now).count() == 1
    assert Booking.objects.filter(status="CANCELLED", cancelled_at__lt=now).count() == 1
    assert Booking.objects.filter(status="CONFIRMED", slot__starts_at__gt=now).count() == 2
    assert Slot.objects.filter(is_open=False, starts_at__gt=now).count() == 2
    assert Slot.objects.filter(starts_at__gt=now + timedelta(days=25)).exists()
    assert not Hold.objects.filter(status=Hold.Status.HELD).exists()
    assert not NotificationOutbox.objects.exists()
    base = Path(settings.BASE_DIR).parent / "frontend" / "public"
    assert all(
        (base / path).is_file() for path in ResourceImage.objects.values_list("path", flat=True)
    )

    user = User.objects.get(email="alice@bookengine.example.invalid")
    assert user.check_password(settings.DEMO_PASSWORD)
    resource = Resource.objects.get(slug="demo-salle-akwaba")
    Resource.objects.filter(pk=resource.pk).update(price_xaf=12345)
    reopened = (
        AuditEvent.objects.filter(result="DEMO", type=AuditEvent.Type.SLOT_CLOSED).first().slot
    )
    Slot.objects.filter(pk=reopened.pk).update(is_open=True)
    count = Slot.objects.count()
    settings.DEMO_PASSWORD = "Change!Dune7Autre"
    output = StringIO()
    call_command("seed_demo", stdout=output)
    assert (
        output.getvalue().strip()
        == "Created 0 accounts, 0 resources, 0 upcoming slots, 0 bookings and 0 closures."
    )
    user.refresh_from_db()
    resource.refresh_from_db()
    reopened.refresh_from_db()
    assert not user.check_password(settings.DEMO_PASSWORD)
    assert resource.price_xaf == 12345
    assert reopened.is_open
    assert Slot.objects.count() == count


def test_demo_requires_explicit_password(settings):
    settings.DEMO_PASSWORD = ""
    with pytest.raises(CommandError, match="DEMO_PASSWORD"):
        call_command("seed_demo")
    assert not User.objects.exists()
