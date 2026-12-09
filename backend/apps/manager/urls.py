from django.urls import path

from apps.audit.views import ManagerAuditView
from apps.bookings.reservation_views import ManagerCancelBookingView

from .views import (
    ManagerBookingDetailView,
    ManagerBookingListView,
    ManagerCalendarView,
    ManagerResourceDetailView,
    ManagerResourceListView,
    ManagerScheduleView,
    ManagerSlotView,
    ManagerStatsView,
)

urlpatterns = [
    path("stats/", ManagerStatsView.as_view(), name="manager-stats"),
    path("resources/", ManagerResourceListView.as_view(), name="manager-resource-list"),
    path(
        "resources/<uuid:resource_id>/",
        ManagerResourceDetailView.as_view(),
        name="manager-resource-detail",
    ),
    path(
        "resources/<uuid:resource_id>/schedule/",
        ManagerScheduleView.as_view(),
        name="manager-schedule",
    ),
    path("calendar/", ManagerCalendarView.as_view(), name="manager-calendar"),
    path("slots/<uuid:slot_id>/close/", ManagerSlotView.as_view(), name="manager-slot-close"),
    path(
        "slots/<uuid:slot_id>/open/",
        ManagerSlotView.as_view(is_open=True),
        name="manager-slot-open",
    ),
    path("bookings/", ManagerBookingListView.as_view(), name="manager-booking-list"),
    path(
        "bookings/<uuid:booking_id>/",
        ManagerBookingDetailView.as_view(),
        name="manager-booking-detail",
    ),
    path(
        "bookings/<uuid:booking_id>/cancel/",
        ManagerCancelBookingView.as_view(),
        name="manager-booking-cancel",
    ),
    path("audit/", ManagerAuditView.as_view(), name="manager-audit"),
]
