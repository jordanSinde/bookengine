from django.urls import path

from .views import ResourceDetailView, ResourceListView, ResourceSlotsView

urlpatterns = [
    path("", ResourceListView.as_view(), name="resource-list"),
    path("<uuid:resource_id>/", ResourceDetailView.as_view(), name="resource-detail"),
    path("<uuid:resource_id>/slots/", ResourceSlotsView.as_view(), name="resource-slots"),
]
