from datetime import UTC

from rest_framework import serializers

from .models import Booking
from .selectors import effective_booking_status


class ConfirmBodySerializer(serializers.Serializer):
    hold_id = serializers.UUIDField()


class ConfirmSerializer(ConfirmBodySerializer):
    key = serializers.RegexField(r"\A[A-Za-z0-9._:-]{1,128}\Z", trim_whitespace=False)


class CancelBookingSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ManagerCancelBookingSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class BookingFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Booking.Status.values, required=False)
    date = serializers.DateField(required=False)


class BookingSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(source="slot.starts_at", default_timezone=UTC)
    ends_at = serializers.DateTimeField(source="slot.ends_at", default_timezone=UTC)
    created_at = serializers.DateTimeField(default_timezone=UTC)
    cancelled_at = serializers.DateTimeField(default_timezone=UTC, allow_null=True)
    resource_id = serializers.UUIDField(source="slot.resource_id")
    resource_name = serializers.CharField(source="slot.resource.name")
    status = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = (
            "id",
            "reference",
            "slot_id",
            "hold_id",
            "resource_id",
            "resource_name",
            "status",
            "price_xaf",
            "starts_at",
            "ends_at",
            "created_at",
            "cancelled_at",
            "cancellation_reason",
            "can_cancel",
        )

    def get_status(self, booking) -> str:
        return effective_booking_status(booking, self.context["now"])

    def get_can_cancel(self, booking) -> bool:
        return (
            booking.status == Booking.Status.CONFIRMED
            and booking.slot.starts_at > self.context["now"]
        )
