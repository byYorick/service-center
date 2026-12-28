from django.utils import timezone
from rest_framework import serializers

from apps.trade.models import PurchaseRequest, PurchaseRequestItem, Supplier, SupplierOffer
from apps.warehouse.models import LotCondition, Part


class QuantityField(serializers.DecimalField):
    def __init__(self, **kwargs):
        super().__init__(max_digits=12, decimal_places=3, coerce_to_string=True, **kwargs)


class MoneyField(serializers.DecimalField):
    def __init__(self, **kwargs):
        super().__init__(max_digits=12, decimal_places=2, coerce_to_string=True, **kwargs)


class SupplierOfferSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)

    class Meta:
        model = SupplierOffer
        fields = (
            "id",
            "supplier",
            "supplier_name",
            "part",
            "part_article",
            "part_name",
            "vendor_sku",
            "url",
            "unit_price",
            "delivery_cost",
            "currency",
            "pack_size",
            "minimum_quantity",
            "order_multiple",
            "available_quantity",
            "lead_days",
            "observed_at",
            "valid_until",
            "source",
        )
        read_only_fields = ("id", "supplier_name", "part_article", "part_name")
        validators = []
        extra_kwargs = {
            "observed_at": {"required": False},
            "url": {"allow_blank": True},
        }

    def validate(self, attrs):
        if self.instance is None:
            attrs.setdefault("observed_at", timezone.now())
            attrs.setdefault("pack_size", 1)
            attrs.setdefault("minimum_quantity", 1)
            attrs.setdefault("order_multiple", 1)
            attrs.setdefault("delivery_cost", None)
        return attrs


class OfferComparisonQuerySerializer(serializers.Serializer):
    part = serializers.IntegerField(min_value=1)
    quantity = QuantityField()


class OfferComparisonSerializer(serializers.Serializer):
    offer = SupplierOfferSerializer()
    quantity = serializers.DecimalField(max_digits=30, decimal_places=3, coerce_to_string=True)
    goods_total = serializers.DecimalField(max_digits=30, decimal_places=2, coerce_to_string=True)
    total = serializers.DecimalField(
        max_digits=30,
        decimal_places=2,
        coerce_to_string=True,
        allow_null=True,
    )
    availability = serializers.ChoiceField(choices=("enough", "shortfall", "unknown"))
    fresh = serializers.BooleanField()


class SupplyReceiptSerializer(serializers.Serializer):
    purchase_id = serializers.IntegerField()
    status = serializers.CharField(source="purchase.status")
    document_number = serializers.CharField(source="purchase.document_number")
    date = serializers.DateField(source="purchase.date")
    quantity = QuantityField()
    reserved = QuantityField()


class PurchaseRequestItemSerializer(serializers.ModelSerializer):
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    order_id = serializers.IntegerField(
        source="requirement.order_id", read_only=True, allow_null=True
    )
    order_number = serializers.CharField(
        source="requirement.order.number", read_only=True, allow_null=True
    )
    unit = serializers.CharField(source="part.unit", read_only=True)
    receipts = SupplyReceiptSerializer(source="receipt_items", many=True, read_only=True)
    received = QuantityField(read_only=True)
    drafted = QuantityField(read_only=True)

    class Meta:
        model = PurchaseRequestItem
        fields = (
            "id",
            "part",
            "part_article",
            "part_name",
            "requirement",
            "order_id",
            "order_number",
            "offer",
            "quantity",
            "coverage",
            "quoted_price",
            "quoted_currency",
            "unit",
            "receipts",
            "received",
            "drafted",
        )
        read_only_fields = fields


class PurchaseRequestSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    items = PurchaseRequestItemSerializer(source="received_items", many=True, read_only=True)
    fully_received = serializers.BooleanField(read_only=True)
    overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = PurchaseRequest
        fields = (
            "id",
            "date",
            "updated_at",
            "supplier",
            "supplier_name",
            "status",
            "expected_on",
            "comment",
            "confirmed_at",
            "cancelled_at",
            "cancellation_reason",
            "fully_received",
            "overdue",
            "items",
        )
        read_only_fields = fields


class PurchaseRequestLineWriteSerializer(serializers.Serializer):
    expected_shortage = QuantityField(required=False)
    part = serializers.PrimaryKeyRelatedField(queryset=Part.objects.all())
    requirement = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    offer = serializers.PrimaryKeyRelatedField(
        queryset=SupplierOffer.objects.all(),
        required=False,
        allow_null=True,
    )
    quantity = QuantityField()


class PurchaseRequestWriteSerializer(serializers.Serializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
    expected_on = serializers.DateField()
    comment = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")
    items = PurchaseRequestLineWriteSerializer(many=True, allow_empty=False, max_length=100)


class RequestRevisionSerializer(PurchaseRequestWriteSerializer):
    revision = serializers.DateTimeField()


class RequestConfirmSerializer(serializers.Serializer):
    revision = serializers.DateTimeField(required=False)


class PurchaseRequestCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class ReceiptItemWriteSerializer(serializers.Serializer):
    item = serializers.IntegerField(min_value=1)
    quantity = QuantityField()
    unit_cost = MoneyField(required=False, allow_null=True)
    sale_price = MoneyField(required=False, allow_null=True)
    condition = serializers.ChoiceField(choices=LotCondition.choices, required=False)


class ReceiptCreateSerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    items = ReceiptItemWriteSerializer(many=True, allow_empty=False, max_length=100)
    document_number = serializers.CharField(
        required=False, allow_blank=True, max_length=64, default=""
    )
    comment = serializers.CharField(required=False, allow_blank=True, max_length=1000, default="")


class ProcurementNeedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    part = serializers.IntegerField(source="part_id")
    order_id = serializers.IntegerField()
    order_number = serializers.CharField(source="order.number")
    remaining = QuantityField()


class NeedTimingSerializer(serializers.Serializer):
    order = serializers.IntegerField()
    number = serializers.CharField()
    due = serializers.DateField(allow_null=True)
    amount = QuantityField()
    covered = QuantityField()


class ArrivalSerializer(serializers.Serializer):
    request = serializers.IntegerField()
    supplier = serializers.CharField()
    eta = serializers.DateField(allow_null=True)
    amount = QuantityField()
    late = serializers.BooleanField()
    committed = QuantityField()


class DeficitSerializer(serializers.Serializer):
    deadline = serializers.DateField(allow_null=True)
    deadline_shortage = QuantityField()
    needs = NeedTimingSerializer(many=True)
    arrivals = ArrivalSerializer(many=True)
    priced = serializers.BooleanField()
    part = serializers.IntegerField()
    article = serializers.CharField()
    name = serializers.CharField()
    unit = serializers.CharField()
    target = QuantityField()
    issued = serializers.DecimalField(max_digits=12, decimal_places=3)
    quarantine = serializers.DecimalField(max_digits=12, decimal_places=3)
    minimum_shortage = serializers.DecimalField(max_digits=12, decimal_places=3)
    physical = QuantityField()
    available = QuantityField()
    reserved = QuantityField()
    demand = QuantityField()
    expected = QuantityField()
    urgent_shortage = QuantityField()
    repair_shortage = QuantityField()
    suggested = QuantityField()
