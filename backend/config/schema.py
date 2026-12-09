from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers


class APIErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    fields = serializers.JSONField(required=False)
    correlation_id = serializers.UUIDField(required=False)
    hold_id = serializers.UUIDField(required=False)


CSRF_HEADER = OpenApiParameter(
    "X-CSRFToken",
    str,
    OpenApiParameter.HEADER,
    required=True,
    description="Current CSRF token from the application cookie or the CSRF endpoint.",
)
PAGE_PARAMETERS = [
    OpenApiParameter("page", int, description="Page number."),
    OpenApiParameter("page_size", int, description="Results per page, at most 50."),
]


def api_responses(serializer, *, success=200, errors=(400, 403)):
    return {success: serializer, **dict.fromkeys((*errors, 500), APIErrorSerializer)}


def page_response(name, serializer):
    return inline_serializer(
        name,
        fields={
            "count": serializers.IntegerField(),
            "next": serializers.URLField(allow_null=True),
            "previous": serializers.URLField(allow_null=True),
            "results": serializer(many=True),
        },
    )
