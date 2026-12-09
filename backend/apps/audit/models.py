from uuid import uuid4

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    class Type(models.TextChoices):
        HOLD_CREATED = "HOLD_CREATED"
        HOLD_CANCELLED = "HOLD_CANCELLED"
        HOLD_EXPIRED = "HOLD_EXPIRED"
        HOLD_ATTACHED = "HOLD_ATTACHED"
        HOLD_CONFLICT = "HOLD_CONFLICT"
        BOOKING_CONFIRMED = "BOOKING_CONFIRMED"
        BOOKING_CANCELLED = "BOOKING_CANCELLED"
        BOOKING_COMPLETED = "BOOKING_COMPLETED"
        RESOURCE_CREATED = "RESOURCE_CREATED"
        RESOURCE_UPDATED = "RESOURCE_UPDATED"
        SCHEDULE_UPDATED = "SCHEDULE_UPDATED"
        SLOT_CLOSED = "SLOT_CLOSED"
        SLOT_OPENED = "SLOT_OPENED"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    type = models.CharField(max_length=40, choices=Type)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    slot = models.ForeignKey("resources.Slot", on_delete=models.PROTECT, null=True)
    resource = models.ForeignKey("resources.Resource", on_delete=models.PROTECT, null=True)
    booking = models.ForeignKey("bookings.Booking", on_delete=models.PROTECT, null=True)
    result = models.CharField(max_length=48)
    correlation_id = models.UUIDField(default=uuid4)
    created_at = models.DateTimeField(auto_now_add=True)
