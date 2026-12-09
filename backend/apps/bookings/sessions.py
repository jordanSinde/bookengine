from dataclasses import dataclass
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils.crypto import salted_hmac

from .errors import session_required
from .models import BookingSession


@dataclass(frozen=True)
class Principal:
    booking_session_id: UUID
    session_digest: str
    user_id: int | None
    lab_run_id: UUID | None = None

    def hold_owner(self):
        if self.user_id is not None:
            return Q(user_id=self.user_id)
        return Q(
            user__isnull=True,
            booking_session_id=self.booking_session_id,
            booking_session__revoked_at__isnull=True,
        )


def session_digest(request):
    # Loading the session clears an unknown or expired Django session key.
    request.session.get("booking_initialized")
    if request.session.session_key is None:
        return None
    return salted_hmac(
        "bookengine.booking-session", request.session.session_key, algorithm="sha256"
    ).hexdigest()


def initialize_booking_session(request):
    request.session.setdefault("booking_initialized", True)
    if request.session.session_key is None:
        request.session.create()
    digest = session_digest(request)
    booking_session, _ = BookingSession.objects.get_or_create(
        session_digest=digest, lab_run_id=None, defaults={"user_id": request.user.pk}
    )
    if booking_session.revoked_at is not None or booking_session.user_id != request.user.pk:
        raise session_required()


def request_principal(request):
    digest = session_digest(request)
    if digest is None:
        return None
    booking_session = BookingSession.objects.filter(
        session_digest=digest,
        lab_run_id=None,
        user_id=request.user.pk,
        revoked_at__isnull=True,
    ).first()
    if booking_session is None:
        return None
    return Principal(booking_session.pk, digest, booking_session.user_id)


def require_principal(request):
    principal = request_principal(request)
    if principal is None:
        raise session_required()
    return principal


def lock_principal(principal):
    if principal.user_id is not None:
        get_user_model().objects.select_for_update(no_key=True).get(pk=principal.user_id)
    booking_session = (
        BookingSession.objects.select_for_update(no_key=True)
        .filter(
            id=principal.booking_session_id,
            session_digest=principal.session_digest,
            lab_run_id=principal.lab_run_id,
            user_id=principal.user_id,
            revoked_at__isnull=True,
        )
        .first()
    )
    if booking_session is None:
        raise session_required()
    return booking_session
