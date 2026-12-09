from collections.abc import Mapping

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.response import Response

from apps.accounts.permissions import IsManager
from config.api import SessionAPIView, StandardPagination
from config.schema import CSRF_HEADER, PAGE_PARAMETERS, api_responses, page_response

from .models import Booking
from .reservation_serializers import (
    BookingFilterSerializer,
    BookingSerializer,
    CancelBookingSerializer,
    ConfirmBodySerializer,
    ConfirmSerializer,
    ManagerCancelBookingSerializer,
)
from .reservations import cancel_booking, confirm_booking
from .selectors import bookings_with_status
from .sessions import require_principal


def _owned_bookings(request):
    return Booking.objects.filter(
        user=request.user, slot__resource__lab_run_id=None
    ).select_related("slot__resource")


def _booking_data(booking):
    return BookingSerializer(booking, context={"now": timezone.now()}).data


class ConfirmBookingView(SessionAPIView):
    @extend_schema(
        request=ConfirmBodySerializer,
        parameters=[
            CSRF_HEADER,
            OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True),
        ],
        responses={
            **api_responses(BookingSerializer, success=201, errors=(400, 403, 404, 409, 410)),
            200: BookingSerializer,
        },
    )
    def post(self, request):
        payload = request.data
        if isinstance(payload, Mapping):
            payload = {
                "hold_id": payload.get("hold_id"),
                "key": request.headers.get("Idempotency-Key"),
            }
        serializer = ConfirmSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        booking, created = confirm_booking(require_principal(request), **serializer.validated_data)
        return Response(
            _booking_data(booking),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class BookingListView(SessionAPIView):
    @extend_schema(
        operation_id="list_bookings",
        parameters=[BookingFilterSerializer, *PAGE_PARAMETERS],
        responses=api_responses(
            page_response("ClientBookingsPage", BookingSerializer), errors=(400, 403, 404)
        ),
    )
    def get(self, request):
        serializer = BookingFilterSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        now = timezone.now()
        bookings = _owned_bookings(request)
        if "status" in filters:
            bookings = bookings_with_status(bookings, filters["status"], now)
        if "date" in filters:
            bookings = bookings.filter(slot__starts_at__date=filters["date"])

        pagination = StandardPagination()
        page = pagination.paginate_queryset(bookings.order_by("-slot__starts_at", "-pk"), request)
        return pagination.get_paginated_response(
            BookingSerializer(page, many=True, context={"now": now}).data
        )


class BookingDetailView(SessionAPIView):
    @extend_schema(responses=api_responses(BookingSerializer, errors=(403, 404)))
    def get(self, request, booking_id):
        return Response(_booking_data(get_object_or_404(_owned_bookings(request), pk=booking_id)))


class CancelBookingView(SessionAPIView):
    serializer_class = CancelBookingSerializer
    as_manager = False

    @extend_schema(
        request=CancelBookingSerializer,
        parameters=[CSRF_HEADER],
        responses=api_responses(BookingSerializer, errors=(400, 403, 404, 409)),
    )
    def post(self, request, booking_id):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = cancel_booking(
            require_principal(request),
            booking_id,
            as_manager=self.as_manager,
            **serializer.validated_data,
        )
        return Response(_booking_data(booking))


@extend_schema_view(
    post=extend_schema(
        request=ManagerCancelBookingSerializer,
        parameters=[CSRF_HEADER],
        responses=api_responses(BookingSerializer, errors=(400, 403, 404, 409)),
    ),
)
class ManagerCancelBookingView(CancelBookingView):
    permission_classes = [IsManager]
    serializer_class = ManagerCancelBookingSerializer
    as_manager = True
