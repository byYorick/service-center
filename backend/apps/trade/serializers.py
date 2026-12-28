from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.core.validators import URLValidator
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import PaymentMethod
from apps.finance.selectors import sale_settlement
from apps.finance.serializers import PaymentSerializer
from apps.trade.models import (
    Purchase,
    PurchaseItem,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    Supplier,
    Teardown,
    TeardownItem,
)
from apps.trade.selectors import purchase_total, sale_totals
from apps.warehouse.models import LotCondition
from apps.warehouse.permissions import user_can_view_cost

_MONEY_QUANT = Decimal("0.01")


def _money(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP):.2f}"


def _request_user(serializer: serializers.Serializer):
    request = serializer.context.get("request")
    return getattr(request, "user", None) if request is not None else None


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = (
            "id",
            "name",
            "phone",
            "contact_person",
            "website",
            "note",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class SupplierMatchSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    exclude_id = serializers.IntegerField(min_value=1, required=False)


class SupplierWebsiteField(serializers.URLField):
    def __init__(self):
        super().__init__(
            max_length=500,
            required=False,
            allow_blank=True,
            validators=[URLValidator(schemes=["https", "http"])],
        )


class SupplierWriteSerializer(serializers.Serializer):
    website = SupplierWebsiteField()
    name = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    contact_person = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="",
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False, default=True)


class SupplierUpdateSerializer(serializers.Serializer):
    website = SupplierWebsiteField()
    name = serializers.CharField(max_length=255, required=False)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    contact_person = serializers.CharField(max_length=255, required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class PurchasePlacementSerializer(serializers.Serializer):
    location = serializers.IntegerField()
    location_code = serializers.CharField()
    location_name = serializers.CharField()
    quantity = serializers.CharField()


class PurchaseSuggestedLocationSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()


class PurchaseItemSerializer(serializers.ModelSerializer):
    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_unit = serializers.CharField(source="part.unit", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.SerializerMethodField()
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        allow_null=True,
    )
    line_total = serializers.SerializerMethodField()
    reserved_for_order = serializers.IntegerField(
        source="reserved_for_order_id",
        read_only=True,
        allow_null=True,
    )
    request_id = serializers.IntegerField(
        source="request_item.request_id",
        read_only=True,
        allow_null=True,
        default=None,
    )
    reserved_for_order_number = serializers.SerializerMethodField()
    lot = serializers.IntegerField(source="lot_id", read_only=True, allow_null=True)
    placements = serializers.SerializerMethodField()
    suggested_locations = serializers.SerializerMethodField()
    unplaced_quantity = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseItem
        fields = (
            "id",
            "part",
            "part_article",
            "part_unit",
            "pack_size",
            "part_name",
            "condition",
            "quantity",
            "unit_cost",
            "sale_price",
            "line_total",
            "reserved_for_order",
            "request_item",
            "request_id",
            "reserved_for_order_number",
            "lot",
            "placements",
            "suggested_locations",
            "unplaced_quantity",
        )
        read_only_fields = fields

    def get_unit_cost(self, obj: PurchaseItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.unit_cost)

    def get_line_total(self, obj: PurchaseItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.quantity * obj.unit_cost)

    def get_reserved_for_order_number(self, obj: PurchaseItem) -> str | None:
        order = obj.reserved_for_order
        if order is None:
            return None
        return order.number

    @extend_schema_field(PurchasePlacementSerializer(many=True))
    def get_placements(self, obj: PurchaseItem) -> list[dict]:
        return [
            {
                "location": row.location_id,
                "location_code": row.location.code,
                "location_name": row.location.name,
                "quantity": f"{row.quantity:.3f}",
            }
            for row in obj.placements.all()
        ]

    @extend_schema_field(PurchaseSuggestedLocationSerializer(many=True))
    def get_suggested_locations(self, obj: PurchaseItem) -> list[dict]:
        from apps.trade.services.placements import suggested_locations

        return [
            {"id": location.pk, "code": location.code, "name": location.name}
            for location in suggested_locations(obj.part)
        ]

    @extend_schema_field(serializers.CharField())
    def get_unplaced_quantity(self, obj: PurchaseItem) -> str:
        placed = sum((row.quantity for row in obj.placements.all()), Decimal("0"))
        return f"{(obj.quantity - placed):.3f}"


class PurchaseListSerializer(serializers.ModelSerializer):
    supplier = serializers.IntegerField(source="supplier_id", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    total = serializers.SerializerMethodField()
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    items_count = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = (
            "id",
            "supplier",
            "supplier_name",
            "date",
            "document_number",
            "status",
            "total",
            "comment",
            "created_by",
            "created_by_name",
            "posted_at",
            "voided_at",
            "items_count",
        )
        read_only_fields = fields

    def get_total(self, obj: Purchase) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        total = getattr(obj, "listed_total", None)
        return _money(purchase_total(purchase=obj) if total is None else total)

    def get_items_count(self, obj: Purchase) -> int:
        annotated = getattr(obj, "items_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.items.count()


class ChargeInputSerializer(serializers.Serializer):
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0))
    freight = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0))
    carrier_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0))
    payment_review = serializers.BooleanField()


class ChargeLineSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    article = serializers.CharField()
    goods = serializers.CharField()
    discount = serializers.CharField()
    freight = serializers.CharField()
    unit = serializers.CharField()
    amount = serializers.CharField()
    difference = serializers.CharField()


class ChargeDetailSerializer(ChargeInputSerializer):
    supplier = serializers.CharField()
    goods = serializers.CharField()
    cash = serializers.CharField(allow_null=True)
    lines = ChargeLineSerializer(many=True)
    errors = serializers.ListField(child=serializers.CharField())


class PurchaseDetailSerializer(serializers.ModelSerializer):
    charges = serializers.SerializerMethodField()

    @extend_schema_field(ChargeDetailSerializer(allow_null=True))
    def get_charges(self, obj):
        from apps.trade.services.charges import breakdown

        return breakdown(obj) if user_can_view_cost(_request_user(self)) else None

    supplier = serializers.IntegerField(source="supplier_id", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    total = serializers.SerializerMethodField()
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    items = PurchaseItemSerializer(many=True, read_only=True)

    class Meta:
        model = Purchase
        fields = (
            "id",
            "supplier",
            "supplier_name",
            "date",
            "document_number",
            "status",
            "total",
            "comment",
            "charges",
            "cash_transaction_id",
            "void_reason",
            "created_by",
            "created_by_name",
            "posted_at",
            "voided_at",
            "created_at",
            "updated_at",
            "items",
        )
        read_only_fields = fields

    def get_total(self, obj: Purchase) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(purchase_total(purchase=obj))


class PurchasePlacementWriteSerializer(serializers.Serializer):
    location = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class PurchaseItemWriteSerializer(serializers.Serializer):
    pack_size = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, allow_null=True, coerce_to_string=True
    )
    part = serializers.IntegerField()
    condition = serializers.ChoiceField(choices=LotCondition.choices)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )
    reserved_for_order = serializers.IntegerField(required=False, allow_null=True, default=None)
    placements = PurchasePlacementWriteSerializer(many=True, required=False, default=list)


class PurchaseCreateSerializer(serializers.Serializer):
    supplier = serializers.IntegerField()
    date = serializers.DateField(required=False)
    document_number = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        default="",
    )
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    items = PurchaseItemWriteSerializer(many=True)


class PurchaseUpdateSerializer(serializers.Serializer):
    charges = ChargeInputSerializer(required=False)
    supplier = serializers.IntegerField(required=False)
    date = serializers.DateField(required=False)
    document_number = serializers.CharField(max_length=64, required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True)
    items = PurchaseItemWriteSerializer(many=True, required=False)


class PurchaseVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PendingPurchaseItemSerializer(serializers.ModelSerializer):
    purchase = serializers.IntegerField(source="purchase_id", read_only=True)
    purchase_date = serializers.DateField(source="purchase.date", read_only=True)
    purchase_status = serializers.CharField(source="purchase.status", read_only=True)
    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.SerializerMethodField()
    lot = serializers.IntegerField(source="lot_id", read_only=True, allow_null=True)
    reserved_for_order = serializers.IntegerField(source="reserved_for_order_id", read_only=True)

    class Meta:
        model = PurchaseItem
        fields = (
            "id",
            "purchase",
            "purchase_date",
            "purchase_status",
            "part",
            "part_article",
            "part_name",
            "condition",
            "quantity",
            "unit_cost",
            "lot",
            "reserved_for_order",
        )
        read_only_fields = fields

    def get_unit_cost(self, obj: PurchaseItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.unit_cost)


class SaleItemSerializer(serializers.ModelSerializer):
    lot = serializers.IntegerField(source="lot_id", read_only=True)
    lot_barcode = serializers.CharField(source="lot.barcode", read_only=True)
    part = serializers.IntegerField(source="lot.part_id", read_only=True)
    part_article = serializers.CharField(source="lot.part.article", read_only=True)
    part_name = serializers.CharField(source="lot.part.name", read_only=True)
    condition = serializers.CharField(source="lot.condition", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    unit_cost = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()
    line_cost = serializers.SerializerMethodField()
    line_margin = serializers.SerializerMethodField()

    class Meta:
        model = SaleItem
        fields = (
            "id",
            "lot",
            "lot_barcode",
            "part",
            "part_article",
            "part_name",
            "condition",
            "quantity",
            "price",
            "unit_cost",
            "line_total",
            "line_cost",
            "line_margin",
        )
        read_only_fields = fields

    def get_unit_cost(self, obj: SaleItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        if obj.unit_cost is None:
            return None
        return _money(obj.unit_cost)

    def get_line_total(self, obj: SaleItem) -> str:
        return _money(obj.quantity * obj.price) or "0.00"

    def get_line_cost(self, obj: SaleItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        if obj.unit_cost is None:
            return None
        return _money(obj.quantity * obj.unit_cost)

    def get_line_margin(self, obj: SaleItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        if obj.unit_cost is None:
            return None
        return _money(obj.quantity * obj.price - obj.quantity * obj.unit_cost)


class SaleItemBatchSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    results = SaleItemSerializer(many=True, read_only=True)


class SaleReturnItemSerializer(serializers.ModelSerializer):
    sale_item = serializers.IntegerField(source="sale_item_id", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.SerializerMethodField()

    class Meta:
        model = SaleReturnItem
        fields = ("id", "sale_item", "quantity", "unit_cost")
        read_only_fields = fields

    def get_unit_cost(self, obj: SaleReturnItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.unit_cost)


class SaleReturnBriefSerializer(serializers.ModelSerializer):
    items = SaleReturnItemSerializer(many=True, read_only=True)

    class Meta:
        model = SaleReturn
        fields = ("id", "date", "comment", "items")
        read_only_fields = fields


class SaleReturnDetailSerializer(serializers.ModelSerializer):
    sale = serializers.IntegerField(source="sale_id", read_only=True)
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    items = SaleReturnItemSerializer(many=True, read_only=True)

    class Meta:
        model = SaleReturn
        fields = (
            "id",
            "sale",
            "date",
            "comment",
            "created_by",
            "created_at",
            "items",
        )
        read_only_fields = fields


class SaleListSerializer(serializers.ModelSerializer):
    client = serializers.IntegerField(source="client_id", read_only=True, allow_null=True)
    client_name = serializers.SerializerMethodField()
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    total = serializers.SerializerMethodField()
    cost_total = serializers.SerializerMethodField()
    margin = serializers.SerializerMethodField()
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    items_count = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = (
            "id",
            "number",
            "date",
            "status",
            "client",
            "client_name",
            "discount",
            "total",
            "cost_total",
            "margin",
            "created_by",
            "created_by_name",
            "posted_at",
            "voided_at",
            "items_count",
        )
        read_only_fields = fields

    def _totals(self, obj: Sale):
        cached = getattr(obj, "_sale_totals_cache", None)
        if cached is None:
            cached = sale_totals(sale=obj)
            obj._sale_totals_cache = cached
        return cached

    def get_client_name(self, obj: Sale) -> str | None:
        if obj.client_id is None:
            return None
        return obj.client.name

    def get_total(self, obj: Sale) -> str:
        total = getattr(obj, "listed_total", None)
        return _money(self._totals(obj).total if total is None else total) or "0.00"

    def get_cost_total(self, obj: Sale) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        cost = getattr(obj, "listed_cost", None)
        return _money(self._totals(obj).cost_total if cost is None else cost)

    def get_margin(self, obj: Sale) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        total = getattr(obj, "listed_total", None)
        if total is None:
            return _money(self._totals(obj).margin)
        return _money(total - obj.listed_cost)

    def get_items_count(self, obj: Sale) -> int:
        annotated = getattr(obj, "items_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.items.count()


class SaleDetailSerializer(SaleListSerializer):
    comment = serializers.CharField(read_only=True)
    items = SaleItemSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    items_total = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    refunded = serializers.SerializerMethodField()
    returns = SaleReturnBriefSerializer(many=True, read_only=True)

    class Meta(SaleListSerializer.Meta):
        fields = (
            *SaleListSerializer.Meta.fields,
            "comment",
            "items",
            "payments",
            "items_total",
            "paid",
            "refunded",
            "updated_at",
            "returns",
        )
        read_only_fields = fields

    def get_items_total(self, obj: Sale) -> str:
        return _money(self._totals(obj).items_total) or "0.00"

    def _settlement(self, obj: Sale):
        if not hasattr(obj, "_settlement"):
            obj._settlement = sale_settlement(obj)
        return obj._settlement

    def get_paid(self, obj: Sale) -> str:
        return _money(self._settlement(obj).paid) or "0.00"

    def get_refunded(self, obj: Sale) -> str:
        return _money(self._settlement(obj).refunded) or "0.00"


class SaleCreateSerializer(serializers.Serializer):
    client = serializers.IntegerField(required=False, allow_null=True, default=None)
    date = serializers.DateField(required=False)
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class SaleUpdateSerializer(serializers.Serializer):
    expected_updated_at = serializers.DateTimeField(required=False)
    client = serializers.IntegerField(required=False, allow_null=True)
    date = serializers.DateField(required=False)
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        coerce_to_string=True,
    )
    comment = serializers.CharField(required=False, allow_blank=True)


class SaleAllocationSerializer(serializers.Serializer):
    lot = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3)


class SaleItemWriteSerializer(serializers.Serializer):
    allocations = SaleAllocationSerializer(many=True, required=False, allow_empty=False)
    lot = serializers.IntegerField(required=False, allow_null=True, default=None)
    part = serializers.IntegerField(required=False, allow_null=True, default=None)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )

    def validate(self, attrs: dict) -> dict:
        lot = attrs.get("lot")
        part = attrs.get("part")
        has_lot = lot is not None
        has_part = part is not None
        if "allocations" in attrs:
            ids = [row["lot"] for row in attrs["allocations"]]
            if not has_part or len(set(ids)) != len(ids):
                raise serializers.ValidationError(
                    {"allocations": ["Укажите номенклатуру и выберите каждую партию один раз."]}
                )
        if has_lot == has_part:
            raise serializers.ValidationError(
                {
                    "lot": ["Укажите ровно одно из полей: lot или part"],
                    "part": ["Укажите ровно одно из полей: lot или part"],
                },
            )
        return attrs


class SalePostSerializer(serializers.Serializer):
    expected_updated_at = serializers.DateTimeField(required=False)
    method = serializers.ChoiceField(choices=PaymentMethod.choices)


class SaleVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class SaleReturnItemWriteSerializer(serializers.Serializer):
    sale_item = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class SaleReturnCreateSerializer(serializers.Serializer):
    items = SaleReturnItemWriteSerializer(many=True)
    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    comment = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_items(self, value: list) -> list:
        if not value:
            raise serializers.ValidationError("Добавьте хотя бы одну позицию")
        return value


# --- Разборка доноров (слой 11) ---


class TeardownItemSerializer(serializers.ModelSerializer):
    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    estimated_value = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    allocated_cost = serializers.SerializerMethodField()
    lot = serializers.IntegerField(source="lot_id", read_only=True, allow_null=True)
    lot_unit_cost = serializers.SerializerMethodField()
    is_scrap = serializers.SerializerMethodField()

    class Meta:
        model = TeardownItem
        fields = (
            "id",
            "part",
            "part_article",
            "part_name",
            "quantity",
            "estimated_value",
            "allocated_cost",
            "lot",
            "lot_unit_cost",
            "is_scrap",
        )
        read_only_fields = fields

    def get_allocated_cost(self, obj: TeardownItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.allocated_cost)

    def get_lot_unit_cost(self, obj: TeardownItem) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        if obj.lot_id is None:
            return None
        return _money(obj.lot.unit_cost)

    def get_is_scrap(self, obj: TeardownItem) -> bool:
        return obj.estimated_value == Decimal("0.00")


class TeardownListSerializer(serializers.ModelSerializer):
    source_lot = serializers.IntegerField(source="source_lot_id", read_only=True, allow_null=True)
    source_loaner_item = serializers.IntegerField(
        source="source_loaner_item_id",
        read_only=True,
        allow_null=True,
    )
    source_label = serializers.SerializerMethodField()
    source_cost = serializers.SerializerMethodField()
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    items_count = serializers.SerializerMethodField()

    class Meta:
        model = Teardown
        fields = (
            "id",
            "date",
            "status",
            "source_lot",
            "source_loaner_item",
            "source_label",
            "source_cost",
            "items_count",
            "created_by",
            "created_by_name",
            "posted_at",
            "voided_at",
        )
        read_only_fields = fields

    def get_source_label(self, obj: Teardown) -> str:
        if obj.source_lot_id is not None:
            part = obj.source_lot.part
            return f"{part.article} — {part.name}"
        item = obj.source_loaner_item
        return f"{item.inventory_no} — {item.part.name}"

    def get_source_cost(self, obj: Teardown) -> str | None:
        if not user_can_view_cost(_request_user(self)):
            return None
        return _money(obj.source_cost)

    def get_items_count(self, obj: Teardown) -> int:
        annotated = getattr(obj, "items_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.items.count()


class TeardownDetailSerializer(TeardownListSerializer):
    comment = serializers.CharField(read_only=True)
    source_lot_part_article = serializers.SerializerMethodField()
    source_lot_part_name = serializers.SerializerMethodField()
    source_loaner_inventory_no = serializers.SerializerMethodField()
    items = TeardownItemSerializer(many=True, read_only=True)

    class Meta(TeardownListSerializer.Meta):
        fields = (
            "id",
            "date",
            "status",
            "comment",
            "source_lot",
            "source_lot_part_article",
            "source_lot_part_name",
            "source_loaner_item",
            "source_loaner_inventory_no",
            "source_cost",
            "created_by",
            "created_by_name",
            "posted_at",
            "voided_at",
            "items",
        )
        read_only_fields = fields

    def get_source_lot_part_article(self, obj: Teardown) -> str | None:
        if obj.source_lot_id is None:
            return None
        return obj.source_lot.part.article

    def get_source_lot_part_name(self, obj: Teardown) -> str | None:
        if obj.source_lot_id is None:
            return None
        return obj.source_lot.part.name

    def get_source_loaner_inventory_no(self, obj: Teardown) -> str | None:
        if obj.source_loaner_item_id is None:
            return None
        return obj.source_loaner_item.inventory_no


class TeardownCreateSerializer(serializers.Serializer):
    source_lot = serializers.IntegerField(required=False, allow_null=True, default=None)
    source_loaner_item = serializers.IntegerField(required=False, allow_null=True, default=None)
    date = serializers.DateField(required=False)
    comment = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs: dict) -> dict:
        has_lot = attrs.get("source_lot") is not None
        has_loaner = attrs.get("source_loaner_item") is not None
        if has_lot == has_loaner:
            raise BusinessRuleViolation(
                "Укажите ровно один источник: партию или подменную единицу",
                code="teardown_source_xor",
                rule="",
                fields={
                    "source_lot": ["Заполните только одно поле"],
                    "source_loaner_item": ["Заполните только одно поле"],
                },
            )
        return attrs


class TeardownUpdateSerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    comment = serializers.CharField(required=False, allow_blank=True)


class TeardownItemWriteSerializer(serializers.Serializer):
    part = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    estimated_value = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )


class TeardownItemUpdateSerializer(serializers.Serializer):
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        coerce_to_string=True,
    )
    estimated_value = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        coerce_to_string=True,
    )


class TeardownVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_reason(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise BusinessRuleViolation(
                "Укажите причину отмены",
                code="teardown_void_reason_required",
                rule="",
                fields={"reason": ["Обязательное поле"]},
            )
        return cleaned


class TeardownAllocationLineSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    part_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    estimated_value = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    allocated_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    is_scrap = serializers.BooleanField()


class TeardownAllocationPreviewSerializer(serializers.Serializer):
    source_cost = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    lines = TeardownAllocationLineSerializer(many=True)
