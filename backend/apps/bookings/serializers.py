from datetime import UTC

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Hold
from .selectors import effective_status


class HoldRequestSerializer(serializers.Serializer):
    slot_id = serializers.UUIDField()
    capacity = serializers.IntegerField(min_value=1, max_value=2_147_483_647, required=False)


class HoldSerializer(serializers.ModelSerializer):
    expires_at = serializers.DateTimeField(default_timezone=UTC)
    starts_at = serializers.DateTimeField(source="slot.starts_at", default_timezone=UTC)
    ends_at = serializers.DateTimeField(source="slot.ends_at", default_timezone=UTC)
    resource_id = serializers.UUIDField(source="slot.resource_id")
    resource_name = serializers.CharField(source="slot.resource.name")
    status = serializers.SerializerMethodField()
    server_now = serializers.SerializerMethodField()
    booking_id = serializers.UUIDField(source="booking.pk", default=None, allow_null=True)

    class Meta:
        model = Hold
        fields = (
            "id",
            "slot_id",
            "status",
            "resource_id",
            "resource_name",
            "price_xaf",
            "starts_at",
            "ends_at",
            "expires_at",
            "server_now",
            "booking_id",
        )

    def get_status(self, hold) -> str:
        return effective_status(hold, self.context["now"])

    @extend_schema_field(serializers.DateTimeField())
    def get_server_now(self, hold):
        return serializers.DateTimeField(default_timezone=UTC).to_representation(
            self.context["now"]
        )
