from __future__ import annotations

from datetime import date

from django.utils import timezone
from rest_framework import serializers

from apps.common.models import CompanySettings


class CompanySettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanySettings
        fields = (
            "id",
            "name",
            "phone",
            "address",
            "storage_terms",
            "default_warranty_days",
            "loaner_obligations_text",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class CompanySettingsUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    address = serializers.CharField(max_length=512, required=False, allow_blank=True)
    storage_terms = serializers.CharField(required=False, allow_blank=True)
    default_warranty_days = serializers.IntegerField(required=False, min_value=0)
    loaner_obligations_text = serializers.CharField(required=False, allow_blank=True)

    def validate_default_warranty_days(self, value: int) -> int:
        if value > (date.max - timezone.localdate()).days:
            raise serializers.ValidationError("Срок гарантии выходит за пределы календаря.")
        return value

    def validate_phone(self, value: str) -> str:
        if value and not any(c.isdecimal() for c in value):
            raise serializers.ValidationError("Укажите номер телефона с цифрами.")
        return value
