from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "name", "email", "role")
        read_only_fields = fields


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(trim_whitespace=False, max_length=4096, write_only=True)


class RegistrationSerializer(LoginSerializer):
    name = serializers.CharField(max_length=150)

    def validate(self, attrs):
        email = User.objects.normalize_email(attrs["email"])
        candidate = User(email=email, name=attrs["name"])
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        attrs["email"] = email
        return attrs


class HoldTransferSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ATTACHED", "ACCOUNT_HOLD_KEPT"])
    hold_id = serializers.UUIDField()


class SignedInSerializer(AccountSerializer):
    hold_transfer = HoldTransferSerializer(required=False)

    class Meta(AccountSerializer.Meta):
        fields = (*AccountSerializer.Meta.fields, "hold_transfer")
