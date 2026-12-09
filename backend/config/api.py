import logging
from uuid import uuid4

from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import (
    NotAuthenticated,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler, set_rollback

from apps.bookings.errors import BookingError

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class SessionAPIView(APIView):
    pass


class StandardPagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = "page_size"
    max_page_size = 50


def api_exception_handler(exc, context):
    if isinstance(exc, BookingError):
        return Response(exc.data, status=exc.status)
    response = exception_handler(exc, context)
    if response is None:
        correlation_id = str(uuid4())
        logger.error("Unhandled API error [%s] (%s)", correlation_id, type(exc).__name__)
        set_rollback()
        return Response(
            {
                "code": "INTERNAL_ERROR",
                "message": "Une erreur est survenue.",
                "correlation_id": correlation_id,
            },
            status=500,
        )
    if isinstance(exc, ValidationError):
        response.data = {
            "code": "INVALID_INPUT",
            "message": "Certains champs sont invalides.",
            "fields": response.data,
        }
        return response

    code, message = {
        404: ("NOT_FOUND", "Cette information est introuvable."),
        405: ("METHOD_NOT_ALLOWED", "Cette méthode n’est pas disponible."),
        415: ("INVALID_INPUT", "Le format de la requête n’est pas accepté."),
    }.get(response.status_code, ("INVALID_INPUT", "La requête est invalide."))
    if isinstance(exc, NotAuthenticated):
        code, message = "AUTH_REQUIRED", "Connectez-vous pour continuer."
    elif isinstance(exc, PermissionDenied):
        code, message = "FORBIDDEN", "Cette action n’est pas autorisée."
    elif isinstance(exc, Throttled):
        code, message = "RATE_LIMITED", "Trop de tentatives. Réessayez dans un instant."
    response.data = {"code": code, "message": message}
    return response


def csrf_failure(request, reason=""):
    return JsonResponse(
        {"code": "FORBIDDEN", "message": "La vérification CSRF a échoué."},
        status=403,
    )


def api_not_found(request, unmatched=None):
    return JsonResponse(
        {"code": "NOT_FOUND", "message": "Cette information est introuvable."},
        status=404,
    )
