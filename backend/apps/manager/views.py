from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response

from apps.accounts.permissions import IsManager
from apps.audit.models import AuditEvent
from apps.resources.management_services import persist_resource, replace_schedule, set_slot_open
from apps.resources.models import Slot
from config.api import SessionAPIView, StandardPagination
from config.schema import CSRF_HEADER, PAGE_PARAMETERS, api_responses, page_response

from .selectors import calendar, calendar_slots, manager_bookings, resource_list, statistics
from .serializers import (
    CalendarSerializer,
    DateRangeSerializer,
    ManagerBookingDetailSerializer,
    ManagerBookingFiltersSerializer,
    ManagerBookingSerializer,
    ManagerResourceSerializer,
    ManagerSlotSerializer,
    ResourceFiltersSerializer,
    ResourceInputSerializer,
    ResourcePatchSerializer,
    ScheduleInputSerializer,
    ScheduleResultSerializer,
    StatsSerializer,
)


class ManagerView(SessionAPIView):
    permission_classes = [IsManager]

    def paginate(self, queryset, serializer, request, **context):
        pagination = StandardPagination()
        rows = pagination.paginate_queryset(queryset, request)
        return pagination.get_paginated_response(serializer(rows, many=True, context=context).data)


class ManagerResourceListView(ManagerView):
    @extend_schema(
        operation_id="list_manager_resources",
        parameters=[ResourceFiltersSerializer, *PAGE_PARAMETERS],
        responses=api_responses(page_response("ManagerResourcesPage", ManagerResourceSerializer)),
    )
    def get(self, request):
        filters = ResourceFiltersSerializer(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        return self.paginate(
            resource_list(filters.validated_data), ManagerResourceSerializer, request
        )

    @extend_schema(
        parameters=[CSRF_HEADER],
        request=ResourceInputSerializer,
        responses=api_responses(ManagerResourceSerializer, success=201),
    )
    def post(self, request):
        payload = ResourceInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        resource = persist_resource(request.user.pk, **payload.validated_data)
        return Response(ManagerResourceSerializer(resource).data, status=status.HTTP_201_CREATED)


class ManagerResourceDetailView(ManagerView):
    @extend_schema(responses=api_responses(ManagerResourceSerializer))
    def get(self, request, resource_id):
        return Response(
            ManagerResourceSerializer(get_object_or_404(resource_list({}), pk=resource_id)).data
        )

    @extend_schema(
        parameters=[CSRF_HEADER],
        request=ResourcePatchSerializer,
        responses=api_responses(ManagerResourceSerializer, errors=(400, 403, 404, 409)),
    )
    def patch(self, request, resource_id):
        payload = ResourceInputSerializer(data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        resource = persist_resource(request.user.pk, resource_id, **payload.validated_data)
        return Response(ManagerResourceSerializer(resource).data)


class ManagerScheduleView(ManagerView):
    @extend_schema(
        parameters=[CSRF_HEADER],
        request=ScheduleInputSerializer,
        responses=api_responses(ScheduleResultSerializer, errors=(400, 403, 404, 409)),
    )
    def put(self, request, resource_id):
        payload = ScheduleInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        resource, created = replace_schedule(
            request.user.pk, resource_id, payload.validated_data["weekly_schedule"]
        )
        return Response(
            ScheduleResultSerializer(
                {"weekly_schedule": resource.weekly_schedule.all(), "slots_created": created},
            ).data
        )


class ManagerCalendarView(ManagerView):
    @extend_schema(parameters=[DateRangeSerializer], responses=api_responses(CalendarSerializer))
    def get(self, request):
        now = timezone.now()
        filters = DateRangeSerializer(data=request.query_params, context={"now": now})
        filters.is_valid(raise_exception=True)
        period = filters.validated_data
        return Response(
            CalendarSerializer(
                {
                    **period,
                    "server_now": now,
                    "resources": calendar(period, now),
                }
            ).data
        )


class ManagerSlotView(ManagerView):
    is_open = False

    @extend_schema(
        parameters=[CSRF_HEADER],
        request=None,
        responses=api_responses(ManagerSlotSerializer, errors=(403, 404, 409)),
    )
    def post(self, request, slot_id):
        set_slot_open(request.user.pk, slot_id, is_open=self.is_open)
        slot = calendar_slots(Slot.objects.filter(pk=slot_id), timezone.now()).get()
        return Response(ManagerSlotSerializer(slot).data)


class ManagerStatsView(ManagerView):
    @extend_schema(parameters=[DateRangeSerializer], responses=api_responses(StatsSerializer))
    def get(self, request):
        now = timezone.now()
        filters = DateRangeSerializer(data=request.query_params, context={"now": now})
        filters.is_valid(raise_exception=True)
        return Response(StatsSerializer(statistics(filters.validated_data, now)).data)


class ManagerBookingListView(ManagerView):
    @extend_schema(
        operation_id="list_manager_bookings",
        parameters=[ManagerBookingFiltersSerializer, *PAGE_PARAMETERS],
        responses=api_responses(page_response("ManagerBookingsPage", ManagerBookingSerializer)),
    )
    def get(self, request):
        now = timezone.now()
        filters = ManagerBookingFiltersSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        return self.paginate(
            manager_bookings(filters.validated_data, now),
            ManagerBookingSerializer,
            request,
            now=now,
        )


class ManagerBookingDetailView(ManagerView):
    @extend_schema(responses=api_responses(ManagerBookingDetailSerializer, errors=(403, 404)))
    def get(self, request, booking_id):
        now = timezone.now()
        queryset = manager_bookings({}, now).prefetch_related(
            Prefetch(
                "auditevent_set",
                queryset=AuditEvent.objects.select_related("slot").order_by("created_at", "pk"),
            )
        )
        booking = get_object_or_404(queryset, pk=booking_id)
        return Response(ManagerBookingDetailSerializer(booking, context={"now": now}).data)
