from datetime import UTC

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers

from apps.accounts.permissions import IsManager
from config.api import SessionAPIView, StandardPagination
from config.schema import PAGE_PARAMETERS, api_responses, page_response

from .models import AuditEvent


class AuditFilterSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=AuditEvent.Type.values, required=False)
    resource_id = serializers.UUIDField(required=False)
    date = serializers.DateField(required=False)


class AuditEventSerializer(serializers.ModelSerializer):
    resource_id = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(default_timezone=UTC)

    class Meta:
        model = AuditEvent
        fields = (
            "id",
            "type",
            "actor_id",
            "slot_id",
            "resource_id",
            "booking_id",
            "result",
            "correlation_id",
            "created_at",
        )

    def get_resource_id(self, event) -> str | None:
        resource_id = event.resource_id or (event.slot.resource_id if event.slot_id else None)
        return str(resource_id) if resource_id else None


class ManagerAuditView(SessionAPIView):
    permission_classes = [IsManager]

    @extend_schema(
        parameters=[AuditFilterSerializer, *PAGE_PARAMETERS],
        responses=api_responses(
            page_response("ManagerAuditPage", AuditEventSerializer), errors=(400, 403, 404)
        ),
    )
    def get(self, request):
        serializer = AuditFilterSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        events = (
            AuditEvent.objects.exclude(
                Q(resource__lab_run_id__isnull=False)
                | Q(slot__resource__lab_run_id__isnull=False)
                | Q(booking__slot__resource__lab_run_id__isnull=False)
            )
            .select_related("slot")
            .order_by("-created_at", "-pk")
        )
        if "type" in filters:
            events = events.filter(type=filters["type"])
        if "resource_id" in filters:
            resource_id = filters["resource_id"]
            events = events.filter(Q(resource_id=resource_id) | Q(slot__resource_id=resource_id))
        if "date" in filters:
            events = events.filter(created_at__date=filters["date"])

        pagination = StandardPagination()
        page = pagination.paginate_queryset(events, request)
        return pagination.get_paginated_response(AuditEventSerializer(page, many=True).data)
