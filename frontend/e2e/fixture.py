"""Change the expiry of one fixture hold, without exposing an HTTP test endpoint."""

import sys
from pathlib import Path
from uuid import UUID

import django

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
django.setup()

if __name__ == "__main__":
    from apps.bookings.models import HOLD_DURATION, Hold
    from django.conf import settings
    from django.utils import timezone

    if settings.SETTINGS_MODULE != "config.e2e_settings":
        raise SystemExit("This fixture requires the isolated Playwright database.")
    deadline = timezone.now()
    changed = Hold.objects.filter(pk=UUID(sys.argv[1]), status=Hold.Status.HELD).update(
        created_at=deadline - HOLD_DURATION,
        expires_at=deadline,
    )
    if changed != 1:
        raise SystemExit("No active fixture hold was found.")
