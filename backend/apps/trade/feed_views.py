import json
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessRuleViolation
from apps.trade.models import Supplier, SupplierOffer
from apps.trade.permissions import CanChangePurchase, CanViewProcurement
from apps.trade.services.offers import validate_offer
from apps.trade.supply_serializers import SupplierOfferSerializer
from apps.warehouse.models import Part

LIMIT = 1024 * 1024


class OfferFeedUploadSerializer(serializers.Serializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.filter(is_active=True))
    file = serializers.FileField(max_length=180)


class OfferFeedCandidateSerializer(SupplierOfferSerializer):
    class Meta(SupplierOfferSerializer.Meta):
        fields = tuple(field for field in SupplierOfferSerializer.Meta.fields if field != "id")
        read_only_fields = ("supplier_name", "part_article", "part_name")


class OfferFeedRowSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    error = serializers.CharField(allow_blank=True)
    offer = OfferFeedCandidateSerializer(allow_null=True)


def _unpack(upload):
    if not upload.name.lower().endswith(".json") or upload.size > LIMIT:
        raise serializers.ValidationError({"file": "Допустим JSON размером до 1 МиБ."})
    try:
        data = json.loads(upload.read(LIMIT + 1), parse_float=str)
        if not isinstance(data, dict):
            raise ValueError
        url = data.get("source")
        if not isinstance(url, str) or len(url) > 500:
            raise ValueError
        URLValidator(schemes=["https"])(url)
        parsed = urlsplit(url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError
        rows = data.get("offers")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise ValueError
    except (ValueError, RecursionError, DjangoValidationError) as exc:
        raise serializers.ValidationError(
            {
                "file": (
                    "Укажите source с адресом HTTPS без параметров и массив offers из 1–100 строк."
                )
            }
        ) from exc
    return parsed.hostname, rows


def _prepare(item, supplier, host, seen):
    if not isinstance(item, dict):
        return None, "Ожидается объект JSON."
    vendor = item.get("vendor_sku")
    sku = item.get("sku")
    if (
        not isinstance(vendor, str)
        or not vendor.strip()
        or not isinstance(sku, str)
        or not sku.strip()
    ):
        return None, "Укажите vendor_sku и внутренний sku."
    vendor = vendor.strip()
    if vendor in seen:
        return None, "Артикул поставщика повторяется в файле."
    seen.add(vendor)
    if not item.get("observed_at"):
        return None, "Укажите дату проверки предложения."
    if SupplierOffer.objects.filter(supplier=supplier, vendor_sku=vendor).exists():
        return None, "Предложение уже есть. Сверьте его в списке предложений."
    part = Part.objects.filter(sku=sku.strip(), is_active=True).first()
    if part is None:
        return None, "Внутренний SKU не найден среди активной номенклатуры."
    serializer = OfferFeedCandidateSerializer(
        data={
            **item,
            "vendor_sku": vendor,
            "supplier": supplier.pk,
            "part": part.pk,
            "source": f"API · {host}",
        }
    )
    if not serializer.is_valid():
        return None, "; ".join(f"{key}: {value[0]}" for key, value in serializer.errors.items())
    candidate = SupplierOffer(**serializer.validated_data)
    try:
        validate_offer(candidate)
    except BusinessRuleViolation as exc:
        return None, str(exc)
    return candidate, ""


class OfferFeedPreviewView(APIView):
    permission_classes = [CanViewProcurement, CanChangePurchase]
    parser_classes = [MultiPartParser]

    @extend_schema(request=OfferFeedUploadSerializer, responses=OfferFeedRowSerializer(many=True))
    def post(self, request):
        serializer = OfferFeedUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        host, rows = _unpack(serializer.validated_data["file"])
        seen = set()
        result = []
        for number, item in enumerate(rows, start=1):
            offer, error = _prepare(item, serializer.validated_data["supplier"], host, seen)
            result.append({"row": number, "error": error, "offer": offer})
        return Response(OfferFeedRowSerializer(result, many=True).data)
