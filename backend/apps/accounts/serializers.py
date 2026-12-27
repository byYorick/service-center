from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.roles import ROLE_CHOICES
from apps.accounts.services.permissions import list_permission_codes, user_role


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(label="Логин")
    password = serializers.CharField(
        label="Пароль",
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )


class AccessTokenSerializer(serializers.Serializer):
    access = serializers.CharField()


class MeSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "full_name",
            "phone",
            "is_active",
            "role",
            "permissions",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=ROLE_CHOICES, allow_null=True))
    def get_role(self, obj: User) -> str | None:
        return user_role(obj)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_permissions(self, obj: User) -> list[str]:
        return list_permission_codes(obj)


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "full_name",
            "phone",
            "is_active",
            "role",
            "date_joined",
        )
        read_only_fields = ("id", "date_joined", "role")

    @extend_schema_field(serializers.ChoiceField(choices=ROLE_CHOICES, allow_null=True))
    def get_role(self, obj: User) -> str | None:
        return user_role(obj)


def _validate_password(value: str) -> None:
    if not value.strip():
        raise serializers.ValidationError("Пароль не может состоять только из пробелов.")


class UserCreateSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        min_length=8,
        validators=[_validate_password, validate_password],
        style={"input_type": "password"},
    )
    full_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=ROLE_CHOICES)
    is_active = serializers.BooleanField(required=False, default=True)


class UserUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=ROLE_CHOICES, required=False)
    is_active = serializers.BooleanField(required=False)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        min_length=8,
        validators=[_validate_password, validate_password],
        required=False,
        allow_blank=False,
        style={"input_type": "password"},
    )
