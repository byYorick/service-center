"""Сериализаторы query/ответов API документов (слой 13)."""

from __future__ import annotations

from rest_framework import serializers


class ConsignmentUsageQuerySerializer(serializers.Serializer):
    """Query для consignment_usage_report (контракт 13)."""

    date_from = serializers.DateTimeField(required=False, allow_null=True)
    date_to = serializers.DateTimeField(required=False, allow_null=True)
    warehouse = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class SuggestedDocumentQuerySerializer(serializers.Serializer):
    closure_type = serializers.CharField(required=False, allow_blank=True, default="")


class SuggestedDocumentSerializer(serializers.Serializer):
    document_type = serializers.CharField(allow_null=True)
