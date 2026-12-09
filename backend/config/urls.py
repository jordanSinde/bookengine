import logging

from django.db import OperationalError, connection
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.utils import extend_schema, inline_serializer
from drf_spectacular.views import SpectacularAPIView
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.lab.views import LabRunView
from config.api import api_not_found

logger = logging.getLogger(__name__)


health_status = inline_serializer("HealthStatus", fields={"status": serializers.CharField()})


class HealthView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: health_status, 503: health_status},
    )
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except OperationalError:
            logger.exception("PostgreSQL is unavailable")
            return JsonResponse({"status": "unavailable"}, status=503)
        return JsonResponse({"status": "ok"})


urlpatterns = [
    path("api/v1/health/", HealthView.as_view(), name="health"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/holds/", include("apps.bookings.urls")),
    path("api/v1/bookings/", include("apps.bookings.reservation_urls")),
    path("api/v1/manager/", include("apps.manager.urls")),
    path("api/v1/lab/runs/", LabRunView.as_view(), name="lab-runs"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("api/v1/resources/", include("apps.resources.urls")),
    path("api/v1/<path:unmatched>", api_not_found),
    path("api/v1/", api_not_found),
]
