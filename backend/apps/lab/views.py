from ipaddress import ip_address

from django.conf import settings
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.accounts.models import DEMO_MANAGER_EMAIL, User
from config.api import SessionAPIView
from config.schema import CSRF_HEADER, api_responses

from .runner import SCENARIOS, run_scenario


class DemoLabPermission(BasePermission):
    def has_permission(self, request, view):
        try:
            loopback = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
        except ValueError:
            loopback = False
        if not (settings.DEBUG and settings.ENABLE_LAB and loopback):
            raise NotFound()
        user = request.user
        return (
            user.is_authenticated
            and user.role == User.Role.MANAGER
            and user.email == DEMO_MANAGER_EMAIL
        )


class LabRunInputSerializer(serializers.Serializer):
    scenario = serializers.ChoiceField(choices=SCENARIOS)
    participants = serializers.IntegerField(min_value=2, max_value=100, default=10)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            if set(data) - set(self.fields):
                raise serializers.ValidationError(
                    {"non_field_errors": ["Paramètre de laboratoire inconnu."]}
                )
            if "participants" in data and type(data["participants"]) is not int:
                raise serializers.ValidationError({"participants": "Indiquez un nombre entier."})
        return super().to_internal_value(data)

    def validate(self, attrs):
        if attrs["scenario"] in {"expiration", "cancellation"}:
            if "participants" in self.initial_data and attrs["participants"] != 2:
                raise serializers.ValidationError(
                    {"participants": "Ce scénario utilise deux participants."}
                )
            attrs["participants"] = 2
        return attrs


class LabAttemptSerializer(serializers.Serializer):
    participant = serializers.IntegerField()
    operation = serializers.CharField()
    outcome = serializers.CharField()
    code = serializers.CharField()
    started_ms = serializers.FloatField(allow_null=True)
    duration_ms = serializers.FloatField(allow_null=True)


class LabCheckSerializer(serializers.Serializer):
    code = serializers.CharField()
    expected = serializers.IntegerField()
    measured = serializers.IntegerField()
    passed = serializers.BooleanField()


class LabCountsSerializer(serializers.Serializer):
    success = serializers.IntegerField()
    conflict = serializers.IntegerField()
    error = serializers.IntegerField()


class LabResultSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    scenario = serializers.CharField()
    status = serializers.CharField()
    participants = serializers.IntegerField()
    request_count = serializers.IntegerField()
    peak_concurrency = serializers.IntegerField()
    max_wave_size = serializers.IntegerField()
    active_allocations = serializers.IntegerField()
    elapsed_ms = serializers.FloatField()
    p50_ms = serializers.FloatField(allow_null=True)
    p95_ms = serializers.FloatField(allow_null=True)
    counts = LabCountsSerializer()
    checks = LabCheckSerializer(many=True)
    attempts = LabAttemptSerializer(many=True)


class LabRunView(SessionAPIView):
    permission_classes = [DemoLabPermission]

    @extend_schema(
        responses=api_responses(
            inline_serializer("LabAccess", fields={"enabled": serializers.BooleanField()}),
            errors=(403, 404),
        )
    )
    def get(self, request):
        return Response({"enabled": True})

    @extend_schema(
        request=LabRunInputSerializer,
        parameters=[CSRF_HEADER],
        responses=api_responses(LabResultSerializer, errors=(400, 403, 404, 409)),
    )
    def post(self, request):
        payload = LabRunInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        result = run_scenario(**payload.validated_data)
        return Response(LabResultSerializer(result).data)
