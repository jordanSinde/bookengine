from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.bookings.sessions import initialize_booking_session
from config.api import SessionAPIView
from config.schema import CSRF_HEADER, api_responses

from .models import User
from .serializers import (
    AccountSerializer,
    LoginSerializer,
    RegistrationSerializer,
    SignedInSerializer,
)
from .services import sign_in, sign_out


class LoginThrottle(SimpleRateThrottle):
    scope = "login"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class CsrfView(SessionAPIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses=api_responses(
            inline_serializer("CsrfToken", fields={"csrf_token": serializers.CharField()}),
            errors=(403,),
        )
    )
    def get(self, request):
        initialize_booking_session(request)
        return Response({"csrf_token": get_token(request)})


class RegisterView(SessionAPIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=RegistrationSerializer,
        parameters=[CSRF_HEADER],
        responses=api_responses(SignedInSerializer, success=201),
    )
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                user = User.objects.create_user(**serializer.validated_data)
                hold_transfer = sign_in(request, user)
        except IntegrityError:
            if not User.objects.filter(email=serializer.validated_data["email"]).exists():
                raise
            raise ValidationError({"email": "Ce compte existe déjà."}) from None
        return _signed_in(user, hold_transfer, status.HTTP_201_CREATED)


class LoginView(SessionAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    @extend_schema(
        request=LoginSerializer,
        parameters=[CSRF_HEADER],
        responses=api_responses(SignedInSerializer, errors=(400, 401, 403, 429)),
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request, **serializer.validated_data)
        if user is None:
            return Response(
                {"code": "INVALID_CREDENTIALS", "message": "E-mail ou mot de passe incorrect."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return _signed_in(user, sign_in(request, user), status.HTTP_200_OK)


class LogoutView(SessionAPIView):
    @extend_schema(
        request=None,
        parameters=[CSRF_HEADER],
        responses=api_responses(None, success=204, errors=(403,)),
    )
    def post(self, request):
        sign_out(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(SessionAPIView):
    @extend_schema(responses=api_responses(AccountSerializer, errors=(403,)))
    def get(self, request):
        return Response(AccountSerializer(request.user).data)


def _signed_in(user, hold_transfer, response_status):
    data = AccountSerializer(user).data
    if hold_transfer is not None:
        data["hold_transfer"] = hold_transfer
    return Response(data, status=response_status)
