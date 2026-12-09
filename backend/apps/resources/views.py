from datetime import UTC

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.sessions import request_principal
from config.api import StandardPagination
from config.schema import PAGE_PARAMETERS, api_responses, page_response

from .models import Resource
from .selectors import day_slots, public_resources, search_resources, slots_with_allocation_state
from .serializers import (
    ResourceDetailSerializer,
    ResourceSerializer,
    SearchSerializer,
    SlotDateSerializer,
    SlotSerializer,
)


class ResourceListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="list_resources",
        parameters=[SearchSerializer, *PAGE_PARAMETERS],
        responses=api_responses(
            page_response("PublicResourcesPage", ResourceSerializer), errors=(400, 404)
        ),
    )
    def get(self, request):
        now = timezone.now()
        criteria = request.query_params.dict()
        if "equipment" in criteria:
            criteria["equipment"] = request.query_params.getlist("equipment")
        search = SearchSerializer(data=criteria, context={"now": now})
        search.is_valid(raise_exception=True)

        resources = search_resources(search.validated_data, now)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(resources, request, view=self)
        return paginator.get_paginated_response(ResourceSerializer(page, many=True).data)


class ResourceDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=api_responses(ResourceDetailSerializer, errors=(404,)))
    def get(self, request, resource_id):
        resource = get_object_or_404(
            public_resources().prefetch_related("weekly_schedule"), id=resource_id
        )
        return Response(ResourceDetailSerializer(resource).data)


class ResourceSlotsView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[SlotDateSerializer],
        responses=api_responses(
            inline_serializer(
                "PublicSlots",
                fields={
                    "server_now": serializers.DateTimeField(),
                    "slots": SlotSerializer(many=True),
                },
            ),
            errors=(400, 404),
        ),
    )
    def get(self, request, resource_id):
        resource = get_object_or_404(Resource, id=resource_id, is_active=True, lab_run_id=None)
        now = timezone.now()
        query = SlotDateSerializer(data=request.query_params, context={"now": now})
        query.is_valid(raise_exception=True)
        slots = day_slots(resource.slots.all(), query.validated_data["date"])
        slots = slots_with_allocation_state(slots, now, request_principal(request))
        return Response(
            {
                "server_now": serializers.DateTimeField(default_timezone=UTC).to_representation(
                    now
                ),
                "slots": SlotSerializer(
                    slots,
                    many=True,
                    context={"now": now, "price_xaf": resource.price_xaf},
                ).data,
            }
        )
