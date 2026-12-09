from datetime import UTC, timedelta

from rest_framework import serializers

from .calendar import BOOKING_HORIZON_DAYS, MINIMUM_BOOKING_LEAD, local_date
from .models import Resource, ResourceImage, Slot, WeeklySchedule

MAX_RESOURCE_VALUE = 2_147_483_647


class LocalDateField(serializers.DateField):
    def __init__(self, **kwargs):
        super().__init__(input_formats=["%Y-%m-%d"], **kwargs)

    def to_internal_value(self, value):
        day = super().to_internal_value(value)
        today = local_date(self.context["now"])
        if not today <= day < today + timedelta(days=BOOKING_HORIZON_DAYS):
            raise serializers.ValidationError(
                f"Sélectionnez une date dans les {BOOKING_HORIZON_DAYS} prochains jours."
            )
        return day


class SlotDateSerializer(serializers.Serializer):
    date = LocalDateField()


class SearchSerializer(serializers.Serializer):
    date = LocalDateField(required=False)
    start = serializers.RegexField(r"\A(?:[01][0-9]|2[0-3]):00\Z", required=False)
    end = serializers.RegexField(r"\A(?:[01][0-9]|2[0-4]):00\Z", required=False)
    capacity = serializers.IntegerField(min_value=1, max_value=MAX_RESOURCE_VALUE, required=False)
    type = serializers.ChoiceField(choices=Resource.Type.choices, required=False)
    equipment = serializers.ListField(
        child=serializers.SlugField(max_length=40), allow_empty=False, max_length=20, required=False
    )
    min_price = serializers.IntegerField(min_value=0, max_value=MAX_RESOURCE_VALUE, required=False)
    max_price = serializers.IntegerField(min_value=0, max_value=MAX_RESOURCE_VALUE, required=False)
    sort = serializers.ChoiceField(
        choices=["name", "price_xaf", "-price_xaf", "capacity", "-capacity"], required=False
    )

    def validate(self, attrs):
        start = attrs.get("start")
        end = attrs.get("end")
        if start is not None:
            if "date" not in attrs:
                raise serializers.ValidationError({"date": "Indiquez la date du créneau."})
            attrs["start"] = int(start[:2])
        if end is not None:
            end_hour = int(end[:2])
            if start is None or end_hour <= attrs["start"]:
                raise serializers.ValidationError({"end": "La fin doit suivre le début."})
            attrs["end"] = end_hour
        if attrs.get("min_price", 0) > attrs.get("max_price", MAX_RESOURCE_VALUE):
            raise serializers.ValidationError({"max_price": "Le maximum doit couvrir le minimum."})
        return attrs


class ResourceImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceImage
        fields = ("path", "alt", "position")


class WeeklyScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeeklySchedule
        fields = ("weekday", "start_hour", "end_hour")


class ResourceSerializer(serializers.ModelSerializer):
    images = ResourceImageSerializer(many=True)

    class Meta:
        model = Resource
        fields = (
            "id",
            "name",
            "slug",
            "type",
            "description",
            "location",
            "capacity",
            "price_xaf",
            "equipment",
            "images",
        )


class ResourceDetailSerializer(ResourceSerializer):
    weekly_schedule = WeeklyScheduleSerializer(many=True)

    class Meta(ResourceSerializer.Meta):
        fields = (*ResourceSerializer.Meta.fields, "weekly_schedule")


class SlotSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(default_timezone=UTC)
    ends_at = serializers.DateTimeField(default_timezone=UTC)
    price_xaf = serializers.SerializerMethodField()
    state = serializers.SerializerMethodField()
    is_mine = serializers.BooleanField(default=False, read_only=True)

    class Meta:
        model = Slot
        fields = ("id", "starts_at", "ends_at", "price_xaf", "state", "is_mine")

    def get_price_xaf(self, slot) -> int:
        return self.context["price_xaf"]

    def get_state(self, slot) -> str:
        now = self.context["now"]
        if not slot.is_bookable or slot.starts_at <= now:
            return "UNAVAILABLE"
        if slot.booked:
            return "BOOKED"
        if slot.held:
            return "HELD"
        if slot.starts_at >= now + MINIMUM_BOOKING_LEAD:
            return "AVAILABLE"
        return "UNAVAILABLE"
