from datetime import UTC

from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from config.api import SessionAPIView
from config.schema import CSRF_HEADER, api_responses

from .errors import hold_not_found
from .models import Hold
from .selectors import active_holds
from .serializers import HoldRequestSerializer, HoldSerializer
from .services import cancel_hold, create_hold
from .sessions import require_principal


class AnonymousHoldThrottle(AnonRateThrottle):
    scope = "anonymous_hold"


class HoldCreateView(SessionAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [AnonymousHoldThrottle]

    @extend_schema(
        request=HoldRequestSerializer,
        parameters=[CSRF_HEADER],
        responses={
            **api_responses(HoldSerializer, success=201, errors=(400, 403, 404, 409, 429)),
            200: HoldSerializer,
        },
    )
    def post(self, request):
        principal = require_principal(request)
        serializer = HoldRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = create_hold(principal, **serializer.validated_data)
        return Response(
            HoldSerializer(result.hold, context={"now": result.server_now}).data,
            status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
        )


class HoldCurrentView(SessionAPIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses=api_responses(
            inline_serializer(
                "CurrentHold",
                fields={
                    "hold": HoldSerializer(allow_null=True),
                    "server_now": serializers.DateTimeField(),
                },
            ),
            errors=(403,),
        )
    )
    def get(self, request):
        principal = require_principal(request)
        now = timezone.now()
        hold = (
            active_holds(now)
            .filter(principal.hold_owner(), slot__resource__lab_run_id=None)
            .select_related("slot__resource")
            .first()
        )
        return Response(
            {
                "hold": HoldSerializer(hold, context={"now": now}).data if hold else None,
                "server_now": serializers.DateTimeField(default_timezone=UTC).to_representation(
                    now
                ),
            }
        )


class HoldDetailView(SessionAPIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=api_responses(HoldSerializer, errors=(403, 404)))
    def get(self, request, hold_id):
        principal = require_principal(request)
        hold = (
            Hold.objects.filter(principal.hold_owner(), pk=hold_id, slot__resource__lab_run_id=None)
            .select_related("slot__resource", "booking")
            .first()
        )
        if hold is None:
            raise hold_not_found()
        return Response(HoldSerializer(hold, context={"now": timezone.now()}).data)


class HoldCancelView(SessionAPIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=None,
        parameters=[CSRF_HEADER],
        responses=api_responses(HoldSerializer, errors=(403, 404, 409, 410)),
    )
    def post(self, request, hold_id):
        result = cancel_hold(require_principal(request), hold_id)
        return Response(HoldSerializer(result.hold, context={"now": result.server_now}).data)
