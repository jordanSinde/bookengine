from datetime import UTC, date, timedelta

from django.conf import settings
from rest_framework import serializers

from apps.audit.views import AuditEventSerializer
from apps.bookings.models import Booking
from apps.bookings.reservation_serializers import BookingSerializer
from apps.resources.calendar import local_date
from apps.resources.models import Resource, ResourceImage, Slot
from apps.resources.serializers import (
    MAX_RESOURCE_VALUE,
    ResourceDetailSerializer,
    WeeklyScheduleSerializer,
)


class ManagerResourceSerializer(ResourceDetailSerializer):
    class Meta(ResourceDetailSerializer.Meta):
        fields = (*ResourceDetailSerializer.Meta.fields, "is_active")


class ImageInputSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResourceImage
        fields = ("path", "alt", "position")

    def validate_path(self, value):
        root = (settings.BASE_DIR.parent / "frontend" / "public").resolve()
        path = (root / value).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise serializers.ValidationError("Sélectionnez une image locale disponible.")
        return value


class ResourceInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    slug = serializers.SlugField(max_length=160)
    type = serializers.ChoiceField(choices=Resource.Type.choices)
    description = serializers.CharField(max_length=4000)
    location = serializers.CharField(max_length=200)
    capacity = serializers.IntegerField(min_value=1, max_value=MAX_RESOURCE_VALUE)
    price_xaf = serializers.IntegerField(min_value=0, max_value=MAX_RESOURCE_VALUE)
    equipment = serializers.ListField(
        child=serializers.SlugField(max_length=40),
        max_length=20,
        required=False,
    )
    is_active = serializers.BooleanField(required=False)
    images = ImageInputSerializer(many=True, max_length=10, required=False)


class ResourcePatchSerializer(ResourceInputSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for field in fields.values():
            field.required = False
        return fields


class ResourceFiltersSerializer(serializers.Serializer):
    search = serializers.CharField(max_length=150, required=False)
    type = serializers.ChoiceField(choices=Resource.Type.choices, required=False)
    is_active = serializers.BooleanField(required=False)


class ScheduleIntervalSerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    start_hour = serializers.IntegerField(min_value=0, max_value=23)
    end_hour = serializers.IntegerField(min_value=1, max_value=24)

    def validate(self, attrs):
        if attrs["end_hour"] <= attrs["start_hour"]:
            raise serializers.ValidationError({"end_hour": "Indiquez une fin après le début."})
        return attrs


class ScheduleInputSerializer(serializers.Serializer):
    weekly_schedule = ScheduleIntervalSerializer(many=True, max_length=7)

    def validate_weekly_schedule(self, intervals):
        if len({row["weekday"] for row in intervals}) != len(intervals):
            raise serializers.ValidationError("Indiquez au plus un intervalle par jour.")
        return intervals


class ScheduleResultSerializer(serializers.Serializer):
    weekly_schedule = WeeklyScheduleSerializer(many=True)
    slots_created = serializers.IntegerField()


class DateRangeSerializer(serializers.Serializer):
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    resource_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        start = attrs.get("start_date", local_date(self.context["now"]))
        end = attrs.get("end_date")
        if end is None:
            end = start + timedelta(days=min(6, (date.max - start).days))
        if not start <= end < date.max or (end - start).days >= 31:
            raise serializers.ValidationError(
                {"end_date": "Choisissez une période de 1 à 31 jours inclus."}
            )
        return {**attrs, "start_date": start, "end_date": end}


class ManagerSlotSerializer(serializers.ModelSerializer):
    starts_at = serializers.DateTimeField(default_timezone=UTC)
    ends_at = serializers.DateTimeField(default_timezone=UTC)
    booking_id = serializers.UUIDField(allow_null=True)
    resource_id = serializers.UUIDField()
    state = serializers.ChoiceField(
        choices=["BOOKED", "CLOSED", "HELD", "AVAILABLE", "UNAVAILABLE"]
    )

    class Meta:
        model = Slot
        fields = (
            "id",
            "resource_id",
            "starts_at",
            "ends_at",
            "is_open",
            "is_scheduled",
            "booking_id",
            "state",
        )


class CalendarRowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    is_active = serializers.BooleanField()
    slots = ManagerSlotSerializer(many=True)


class CalendarSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    server_now = serializers.DateTimeField(default_timezone=UTC)
    resources = CalendarRowSerializer(many=True)


class StatsSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    confirmed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    active_resources = serializers.IntegerField()
    open_slots = serializers.IntegerField()
    occupied_slots = serializers.IntegerField()
    occupancy_rate = serializers.DecimalField(max_digits=5, decimal_places=2, allow_null=True)
    booking_conflicts = serializers.IntegerField()


class ManagerBookingFiltersSerializer(serializers.Serializer):
    search = serializers.CharField(max_length=150, required=False)
    reference = serializers.CharField(max_length=35, required=False)
    client = serializers.CharField(max_length=150, required=False)
    resource_id = serializers.UUIDField(required=False)
    date = serializers.DateField(required=False)
    status = serializers.ChoiceField(choices=Booking.Status.values, required=False)


class ManagerBookingSerializer(BookingSerializer):
    client_id = serializers.IntegerField(source="user_id")
    client_name = serializers.CharField(source="user.name")
    client_email = serializers.EmailField(source="user.email")

    class Meta(BookingSerializer.Meta):
        fields = (*BookingSerializer.Meta.fields, "client_id", "client_name", "client_email")


class ManagerBookingDetailSerializer(ManagerBookingSerializer):
    history = AuditEventSerializer(many=True, source="auditevent_set")

    class Meta(ManagerBookingSerializer.Meta):
        fields = (*ManagerBookingSerializer.Meta.fields, "history")
