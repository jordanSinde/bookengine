from uuid import uuid4

from django.db import models

MAX_ATTEMPTS = 5


class NotificationOutbox(models.Model):
    class EventType(models.TextChoices):
        BOOKING_CONFIRMED = "BOOKING_CONFIRMED", "Confirmation de réservation"

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        PROCESSING = "PROCESSING", "En cours"
        SENT = "SENT", "Envoyée"
        FAILED = "FAILED", "Échec"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT)
    event_type = models.CharField(max_length=24, choices=EventType)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    lease_until = models.DateTimeField(null=True)
    lease_token = models.UUIDField(null=True)
    last_error = models.CharField(max_length=40, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="outbox_status_due_idx"),
            models.Index(fields=["status", "lease_until"], name="outbox_status_lease_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["booking", "event_type"], name="outbox_one_event_per_booking"
            ),
            models.CheckConstraint(
                condition=models.Q(event_type="BOOKING_CONFIRMED", attempts__lte=MAX_ATTEMPTS),
                name="outbox_valid_event_attempts",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="PROCESSING", lease_until__isnull=False, lease_token__isnull=False
                    )
                    | models.Q(
                        status__in=["PENDING", "SENT", "FAILED"],
                        lease_until__isnull=True,
                        lease_token__isnull=True,
                    )
                ),
                name="outbox_consistent_lease",
            ),
        ]
