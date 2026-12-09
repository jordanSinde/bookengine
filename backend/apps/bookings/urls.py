from django.urls import path

from .views import HoldCancelView, HoldCreateView, HoldCurrentView, HoldDetailView

urlpatterns = [
    path("", HoldCreateView.as_view(), name="hold-create"),
    path("current/", HoldCurrentView.as_view(), name="hold-current"),
    path("<uuid:hold_id>/", HoldDetailView.as_view(), name="hold-detail"),
    path("<uuid:hold_id>/cancel/", HoldCancelView.as_view(), name="hold-cancel"),
]
