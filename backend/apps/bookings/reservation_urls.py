from django.urls import path

from .reservation_views import (
    BookingDetailView,
    BookingListView,
    CancelBookingView,
    ConfirmBookingView,
)

urlpatterns = [
    path("", BookingListView.as_view(), name="booking-list"),
    path("confirm/", ConfirmBookingView.as_view(), name="booking-confirm"),
    path("<uuid:booking_id>/", BookingDetailView.as_view(), name="booking-detail"),
    path("<uuid:booking_id>/cancel/", CancelBookingView.as_view(), name="booking-cancel"),
]
