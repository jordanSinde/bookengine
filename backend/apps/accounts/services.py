from django.contrib.auth import login, logout
from django.db import transaction
from django.utils import timezone

from apps.bookings.models import BookingSession
from apps.bookings.services import attach_anonymous_hold
from apps.bookings.sessions import session_digest

from .models import User


def _lock_previous_booking_session(request):
    digest = session_digest(request)
    if digest is None:
        return None

    # Also serialize rotation against a bootstrap using a session from before the holds feature.
    previous, _ = BookingSession.objects.select_for_update(no_key=True).get_or_create(
        session_digest=digest, defaults={"user_id": request.user.pk}
    )
    if previous.revoked_at is not None or previous.user_id != request.user.pk:
        return None
    return previous


@transaction.atomic
def sign_in(request, user):
    User.objects.select_for_update(no_key=True).get(pk=user.pk)
    previous = _lock_previous_booking_session(request)

    if request.user.is_authenticated and request.user.pk == user.pk:
        request.session.cycle_key()
    login(request, user)
    request.session["booking_initialized"] = True
    if request.session.session_key is None:
        request.session.create()
    else:
        request.session.save()

    current = BookingSession.objects.create(session_digest=session_digest(request), user=user)
    hold_transfer = None
    if previous is not None:
        if previous.user_id is None:
            hold_transfer = attach_anonymous_hold(previous, current)
        previous.revoked_at = timezone.now()
        previous.save(update_fields=["revoked_at"])
    return hold_transfer


@transaction.atomic
def sign_out(request):
    previous = _lock_previous_booking_session(request)
    if previous is not None:
        previous.revoked_at = timezone.now()
        previous.save(update_fields=["revoked_at"])
    logout(request)
