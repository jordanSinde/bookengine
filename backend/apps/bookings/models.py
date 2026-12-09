from uuid import uuid4

from django.conf import settings
from django.db import models

from apps.resources.calendar import MINIMUM_BOOKING_LEAD

HOLD_DURATION = MINIMUM_BOOKING_LEAD


class BookingSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    session_digest = models.CharField(max_length=64, unique=True)
    lab_run_id = models.UUIDField(null=True, db_index=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True)


class Hold(models.Model):
    class Status(models.TextChoices):
        HELD = "HELD", "Bloqué"
        EXPIRED = "EXPIRED", "Expiré"
        CANCELLED = "CANCELLED", "Abandonné"
        CONSUMED = "CONSUMED", "Confirmé"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    slot = models.ForeignKey("resources.Slot", on_delete=models.PROTECT, related_name="holds")
    booking_session = models.ForeignKey(
        BookingSession, on_delete=models.PROTECT, related_name="holds"
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    status = models.CharField(max_length=9, choices=Status, default=Status.HELD)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    price_xaf = models.PositiveIntegerField()

    class Meta:
        indexes = [models.Index(fields=["status", "expires_at"], name="hold_status_expiry_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["HELD", "EXPIRED", "CANCELLED", "CONSUMED"]),
                name="hold_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at=models.F("created_at") + HOLD_DURATION),
                name="hold_five_minute_duration",
            ),
            models.UniqueConstraint(
                fields=["slot"], condition=models.Q(status="HELD"), name="hold_one_held_per_slot"
            ),
            models.UniqueConstraint(
                fields=["booking_session"],
                condition=models.Q(status="HELD"),
                name="hold_one_held_per_session",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(status="HELD", user__isnull=False),
                name="hold_one_held_per_account",
            ),
        ]


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmée"
        CANCELLED = "CANCELLED", "Annulée"
        COMPLETED = "COMPLETED", "Terminée"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    reference = models.CharField(max_length=35, unique=True)
    slot = models.ForeignKey("resources.Slot", on_delete=models.PROTECT, related_name="bookings")
    hold = models.OneToOneField(Hold, on_delete=models.PROTECT, related_name="booking")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=9, choices=Status, default=Status.CONFIRMED)
    price_xaf = models.PositiveIntegerField()
    created_at = models.DateTimeField()
    cancelled_at = models.DateTimeField(null=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status", "-created_at"], name="booking_history_idx")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["slot"],
                condition=models.Q(status__in=["CONFIRMED", "COMPLETED"]),
                name="booking_one_active_per_slot",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["CONFIRMED", "CANCELLED", "COMPLETED"]),
                name="booking_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="CANCELLED",
                        cancelled_at__isnull=False,
                        cancelled_at__gte=models.F("created_at"),
                    )
                    | models.Q(
                        status__in=["CONFIRMED", "COMPLETED"],
                        cancelled_at__isnull=True,
                        cancellation_reason="",
                    )
                ),
                name="booking_consistent_cancellation",
            ),
        ]


class IdempotencyRecord(models.Model):
    class Operation(models.TextChoices):
        CONFIRM = "CONFIRM", "Confirmation"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    operation = models.CharField(max_length=16, choices=Operation)
    key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "operation", "key"], name="booking_idempotency_operation_key"
            ),
        ]
