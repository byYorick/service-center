from __future__ import annotations

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.warehouse import selectors
from apps.warehouse.component_serializers import (
    ComponentUpdateSerializer,
    ParameterValueSerializer,
    VendorCodeDetailSerializer,
    VendorCodeSerializer,
)
from apps.warehouse.location_serializers import LOCATION_CODE
from apps.warehouse.models import (
    ClientReceipt,
    ClientReceiptItem,
    Inventory,
    InventoryItem,
    LotCondition,
    LotSource,
    Part,
    PartCategory,
    StockLot,
    StockMovement,
)
from apps.warehouse.permissions import user_can_view_cost
from apps.warehouse.services.component_parameters import format_parameter_value


class PartCategorySerializer(serializers.ModelSerializer):
    template = serializers.ListField(child=serializers.CharField(), read_only=True)
    parent_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = PartCategory
        fields = (
            "id",
            "name",
            "parent_id",
            "prefix",
            "template",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "parent_id", "created_at", "updated_at")


class PartCategoryWriteSerializer(serializers.Serializer):
    template = serializers.ListField(
        child=serializers.SlugField(max_length=64), max_length=200, required=False
    )
    name = serializers.CharField(max_length=255)
    parent_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    is_active = serializers.BooleanField(required=False, default=True)


class PartCategoryUpdateSerializer(serializers.Serializer):
    template = serializers.ListField(
        child=serializers.SlugField(max_length=64), max_length=200, required=False
    )
    name = serializers.CharField(max_length=255, required=False)
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)


class PurchaseQuantitiesSerializer(serializers.Serializer):
    quantity = serializers.DecimalField(max_digits=24, decimal_places=3, coerce_to_string=True)
    available = serializers.DecimalField(max_digits=24, decimal_places=3, coerce_to_string=True)


class PurchaseLocationSerializer(PurchaseQuantitiesSerializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    warehouse = serializers.CharField()
    kind = serializers.CharField()


class PurchaseStockSerializer(PurchaseQuantitiesSerializer):
    locations = PurchaseLocationSerializer(many=True)


class PartSerializer(serializers.ModelSerializer):
    stock = PurchaseStockSerializer(
        read_only=True, source="catalog_stock", allow_null=True, default=None
    )
    manufacturer_id = serializers.IntegerField(read_only=True, allow_null=True)
    manufacturer_name = serializers.CharField(
        source="manufacturer.name", read_only=True, default=None, allow_null=True
    )
    category_id = serializers.IntegerField(read_only=True, allow_null=True)
    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
        allow_null=True,
        default=None,
    )
    sale_price = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    min_stock = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    specs = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_specs(self, part: Part) -> list[str]:
        template = part.category.template if part.category_id else []
        rank = {code: index for index, code in enumerate(template)}
        values = sorted(
            part.parameters.all(),
            key=lambda item: (rank.get(item.definition.code, len(rank)), item.definition.name),
        )
        return [label for item in values if (label := format_parameter_value(item))]

    class Meta:
        model = Part
        fields = (
            "id",
            "category_id",
            "category_name",
            "article",
            "sku",
            "stock",
            "manufacturer_id",
            "manufacturer_name",
            "mpn",
            "package",
            "name",
            "unit",
            "sale_price",
            "min_stock",
            "specs",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class PartCardSerializer(serializers.Serializer):
    cell_by_resistance = serializers.BooleanField(required=False)
    component = ComponentUpdateSerializer(required=False)
    manufacturer_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    location_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=2**63 - 1),
        required=False,
        max_length=100,
    )
    vendor_codes = VendorCodeSerializer(many=True, required=False, max_length=100)


class CreatedPartSerializer(PartSerializer):
    cell_codes = serializers.SlugRelatedField(
        source="storage_locations", many=True, read_only=True, slug_field="code"
    )

    class Meta(PartSerializer.Meta):
        fields = (*PartSerializer.Meta.fields, "cell_codes")


class PartWriteSerializer(serializers.Serializer):
    cell_code = serializers.RegexField(LOCATION_CODE, max_length=40, required=False)
    generate_cell = serializers.BooleanField(required=False)
    card = PartCardSerializer(required=False)
    article = serializers.CharField(max_length=64, required=False, allow_blank=True)
    name = serializers.CharField(max_length=255)
    category_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    unit = serializers.CharField(max_length=16, required=False, allow_blank=True, default="шт")
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    min_stock = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        default="0",
        coerce_to_string=True,
    )
    is_active = serializers.BooleanField(required=False, default=True)


class PartUpdateSerializer(serializers.Serializer):
    card = PartCardSerializer(required=False)
    article = serializers.CharField(max_length=64, required=False)
    name = serializers.CharField(max_length=255, required=False)
    category_id = serializers.IntegerField(required=False, allow_null=True)
    unit = serializers.CharField(max_length=16, required=False, allow_blank=True)
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        coerce_to_string=True,
    )
    min_stock = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        coerce_to_string=True,
    )
    is_active = serializers.BooleanField(required=False)


# --- Склад (слой 04) ---


class LotPlacementSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    warehouse_name = serializers.CharField()
    owner_id = serializers.IntegerField(allow_null=True)
    owner_name = serializers.CharField(allow_null=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class StockMovementSerializer(serializers.ModelSerializer):
    location_code = serializers.CharField(source="location.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)

    class Meta:
        model = StockMovement
        fields = (
            "id",
            "warehouse",
            "location",
            "location_code",
            "warehouse_name",
            "owner",
            "quantity",
            "kind",
            "document_ref",
            "comment",
            "created_at",
            "created_by",
        )
        read_only_fields = fields


class LotSerializer(serializers.ModelSerializer):
    """Карточка / строка списка партии. Себестоимость скрывается без view_cost (BR-39)."""

    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True, required=False)
    part_name = serializers.CharField(source="part.name", read_only=True, required=False)
    unit_cost = serializers.SerializerMethodField()
    is_sellable = serializers.SerializerMethodField()
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        allow_null=True,
    )
    balance = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        read_only=True,
    )
    placements = LotPlacementSerializer(many=True, read_only=True)
    movements = serializers.SerializerMethodField()
    teardown = serializers.SerializerMethodField()
    teardown_source_lot = serializers.SerializerMethodField()
    teardown_source_loaner_item = serializers.SerializerMethodField()

    class Meta:
        model = StockLot
        fields = (
            "id",
            "part",
            "part_article",
            "part_name",
            "condition",
            "unit_cost",
            "is_sellable",
            "sale_price",
            "source",
            "source_ref",
            "barcode",
            "received_at",
            "note",
            "balance",
            "placements",
            "movements",
            "teardown",
            "teardown_source_lot",
            "teardown_source_loaner_item",
        )
        read_only_fields = fields

    def _teardown_document(self, obj: StockLot):
        """Документ разборки для партии с source=teardown (слой 11)."""
        if hasattr(obj, "_teardown_document_cache"):
            return obj._teardown_document_cache
        if obj.source != LotSource.TEARDOWN:
            obj._teardown_document_cache = None
            return None
        from django.core.exceptions import ObjectDoesNotExist

        try:
            item = obj.teardown_item
        except ObjectDoesNotExist:
            item = None
        if item is not None:
            obj._teardown_document_cache = item.teardown
            return item.teardown
        # Fallback по source_ref=teardown:{id}.
        ref = obj.source_ref or ""
        if ref.startswith("teardown:"):
            try:
                teardown_id = int(ref.split(":", 1)[1])
            except ValueError:
                obj._teardown_document_cache = None
                return None
            from apps.trade.models import Teardown

            doc = Teardown.objects.filter(pk=teardown_id).first()
            obj._teardown_document_cache = doc
            return doc
        obj._teardown_document_cache = None
        return None

    def get_unit_cost(self, obj: StockLot) -> str | None:
        request = self.context.get("request")
        user = getattr(request, "user", None) if request is not None else None
        if not user_can_view_cost(user):
            return None
        return f"{obj.unit_cost:.2f}"

    def get_is_sellable(self, obj: StockLot) -> bool:
        return selectors.lot_is_sellable(lot=obj)

    def get_movements(self, obj: StockLot) -> list:
        movements = getattr(obj, "_api_movements", None)
        if movements is None:
            return []
        return StockMovementSerializer(movements, many=True).data

    def get_teardown(self, obj: StockLot) -> int | None:
        doc = self._teardown_document(obj)
        return None if doc is None else doc.pk

    def get_teardown_source_lot(self, obj: StockLot) -> int | None:
        doc = self._teardown_document(obj)
        if doc is None:
            return None
        return doc.source_lot_id

    def get_teardown_source_loaner_item(self, obj: StockLot) -> int | None:
        doc = self._teardown_document(obj)
        if doc is None:
            return None
        return doc.source_loaner_item_id


class LotListSerializer(LotSerializer):
    class Meta(LotSerializer.Meta):
        fields = (
            "id",
            "part",
            "part_article",
            "part_name",
            "condition",
            "unit_cost",
            "is_sellable",
            "sale_price",
            "source",
            "source_ref",
            "barcode",
            "received_at",
            "note",
            "balance",
            "placements",
        )


class PartLotSerializer(LotSerializer):
    """Партии позиции: без part_article/part_name."""

    class Meta(LotSerializer.Meta):
        fields = (
            "id",
            "part",
            "condition",
            "unit_cost",
            "is_sellable",
            "sale_price",
            "source",
            "source_ref",
            "barcode",
            "received_at",
            "note",
            "balance",
            "placements",
        )


class PickPreviewAllocationSerializer(serializers.Serializer):
    lot_id = serializers.IntegerField()
    barcode = serializers.CharField()
    condition = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.CharField(required=False, allow_null=True)


class PickPreviewSerializer(serializers.Serializer):
    allocations = PickPreviewAllocationSerializer(many=True)
    total = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class StockRowSerializer(serializers.Serializer):
    part = serializers.IntegerField()
    article = serializers.CharField()
    name = serializers.CharField()
    unit = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    min_stock = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    available_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    reserved_quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, coerce_to_string=True
    )
    issued_quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, coerce_to_string=True
    )
    quarantine_quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, coerce_to_string=True
    )
    below_min = serializers.BooleanField()
    below_available_min = serializers.BooleanField()
    available_deficit = serializers.DecimalField(max_digits=12, decimal_places=3, allow_null=True)
    consignment_quantity = serializers.DecimalField(max_digits=12, decimal_places=3)
    unit_cost_avg = serializers.CharField(required=False, allow_null=True)


class TransferAllocationSerializer(serializers.Serializer):
    lot = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class StockTransferSerializer(serializers.Serializer):
    lot = serializers.IntegerField(required=False, min_value=1)
    from_warehouse = serializers.IntegerField(min_value=1)
    to_warehouse = serializers.IntegerField(min_value=1)
    from_location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    to_location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        required=False,
    )
    allocations = TransferAllocationSerializer(
        many=True, required=False, allow_empty=False, max_length=100
    )
    owner = serializers.IntegerField(required=False, allow_null=True, default=None, min_value=1)
    comment = serializers.CharField(required=False, allow_blank=True, default="", max_length=1000)

    def validate(self, data):
        if "allocations" in data:
            if "lot" in data or "quantity" in data:
                raise serializers.ValidationError(
                    "Укажите список партий или одну партию и количество."
                )
        elif "lot" not in data or "quantity" not in data:
            raise serializers.ValidationError("Укажите партию и количество.")
        return data


class StockTransferResponseSerializer(serializers.Serializer):
    document_ref = serializers.CharField()
    movements = StockMovementSerializer(many=True)


class StockWriteOffSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    warehouse = serializers.IntegerField()
    location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    reason = serializers.CharField(allow_blank=True)
    owner = serializers.IntegerField(required=False, allow_null=True, default=None)


class StockWriteOffBatchSerializer(serializers.Serializer):
    allocations = TransferAllocationSerializer(
        many=True,
        allow_empty=False,
        max_length=100,
    )
    warehouse = serializers.IntegerField(min_value=1)
    location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    reason = serializers.CharField(max_length=1000)
    owner = serializers.IntegerField(required=False, allow_null=True, min_value=1)


class StockOpeningSerializer(serializers.Serializer):
    """Ввод уже имеющихся остатков: без закупки и без кассы."""

    part = serializers.IntegerField()
    warehouse = serializers.IntegerField()
    location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    unit_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        default="0.00",
    )
    condition = serializers.ChoiceField(
        choices=LotCondition.choices,
        required=False,
        default=LotCondition.NEW,
    )
    sale_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        required=False,
        allow_null=True,
        default=None,
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class StockOpeningResultSerializer(serializers.Serializer):
    document_ref = serializers.CharField()
    lot_id = serializers.IntegerField()
    lot_barcode = serializers.CharField()
    movement = StockMovementSerializer()


class InventoryItemSerializer(serializers.ModelSerializer):
    revision = serializers.DateTimeField(source="inventory.updated_at", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_barcode = serializers.CharField(source="lot.barcode", read_only=True)
    part_article = serializers.CharField(source="lot.part.article", read_only=True)
    expected_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    actual_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    difference = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        read_only=True,
    )

    class Meta:
        model = InventoryItem
        fields = (
            "id",
            "lot",
            "lot_barcode",
            "revision",
            "part_article",
            "owner",
            "location",
            "location_code",
            "expected_quantity",
            "actual_quantity",
            "difference",
        )
        read_only_fields = fields


class InventorySerializer(serializers.ModelSerializer):
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    items = InventoryItemSerializer(many=True, read_only=True, required=False)

    class Meta:
        model = Inventory
        fields = (
            "id",
            "warehouse",
            "warehouse_name",
            "date",
            "status",
            "comment",
            "created_by",
            "posted_at",
            "created_at",
            "items",
            "updated_at",
        )
        read_only_fields = fields


class InventoryListSerializer(InventorySerializer):
    class Meta(InventorySerializer.Meta):
        fields = (
            "id",
            "warehouse",
            "warehouse_name",
            "date",
            "status",
            "comment",
            "created_by",
            "posted_at",
            "created_at",
        )


class InventoryCreateSerializer(serializers.Serializer):
    warehouse = serializers.IntegerField()
    date = serializers.DateField(required=False)
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class InventoryLineWriteSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    recount = serializers.BooleanField(required=False, default=False)
    owner = serializers.IntegerField(required=False, allow_null=True, default=None)
    location = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    actual_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )


class InventoryApplyResponseSerializer(serializers.Serializer):
    inventory = InventorySerializer()
    movements = StockMovementSerializer(many=True)


# --- Давальческий учёт (слой 07) ---


class ClientReceiptItemSerializer(serializers.ModelSerializer):
    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    client_unit_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    lot = serializers.IntegerField(source="lot_id", read_only=True, allow_null=True)

    class Meta:
        model = ClientReceiptItem
        fields = (
            "id",
            "part",
            "part_article",
            "part_name",
            "quantity",
            "client_unit_price",
            "condition",
            "note",
            "lot",
        )
        read_only_fields = fields


class ClientReceiptListSerializer(serializers.ModelSerializer):
    client = serializers.IntegerField(source="client_id", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    warehouse = serializers.IntegerField(source="warehouse_id", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    items_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ClientReceipt
        fields = (
            "id",
            "client",
            "client_name",
            "warehouse",
            "warehouse_name",
            "document_number",
            "date",
            "status",
            "comment",
            "created_by",
            "posted_at",
            "created_at",
            "items_count",
        )
        read_only_fields = fields


class ClientReceiptSerializer(ClientReceiptListSerializer):
    items = ClientReceiptItemSerializer(many=True, read_only=True)

    class Meta(ClientReceiptListSerializer.Meta):
        fields = (*ClientReceiptListSerializer.Meta.fields, "items")


class ClientReceiptItemWriteSerializer(serializers.Serializer):
    part = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    client_unit_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    condition = serializers.CharField(required=False, default="new")
    note = serializers.CharField(required=False, allow_blank=True, default="")


class ClientReceiptCreateSerializer(serializers.Serializer):
    client = serializers.IntegerField()
    warehouse = serializers.IntegerField()
    document_number = serializers.CharField(required=False, allow_blank=True, default="")
    date = serializers.DateField(required=False)
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    items = ClientReceiptItemWriteSerializer(many=True)


class ClientStockRowSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    barcode = serializers.CharField()
    part = serializers.IntegerField()
    part_article = serializers.CharField()
    part_name = serializers.CharField()
    warehouse = serializers.IntegerField()
    warehouse_name = serializers.CharField()
    warehouse_kind = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    is_sellable = serializers.BooleanField()
    unit_cost = serializers.CharField(allow_null=True)


class ClientStockMovementSerializer(StockMovementSerializer):
    lot = serializers.IntegerField(source="lot_id", read_only=True)
    part_article = serializers.CharField(source="lot.part.article", read_only=True)
    part_name = serializers.CharField(source="lot.part.name", read_only=True)

    class Meta(StockMovementSerializer.Meta):
        fields = (
            "id",
            "lot",
            "warehouse",
            "location",
            "location_code",
            "warehouse_name",
            "owner",
            "quantity",
            "kind",
            "document_ref",
            "comment",
            "created_at",
            "created_by",
            "part_article",
            "part_name",
        )
        read_only_fields = fields


class TakeForRepairSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    order = serializers.IntegerField()
    from_warehouse = serializers.IntegerField(required=False)


class ReturnToClientSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    warehouse = serializers.IntegerField()
    from_warehouse = serializers.IntegerField(required=False)


class ReceiveRemovedSerializer(serializers.Serializer):
    order = serializers.IntegerField()
    part = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    warehouse = serializers.IntegerField()
    note = serializers.CharField(required=False, allow_blank=True, default="")


class ConsignmentTransferResponseSerializer(serializers.Serializer):
    document_ref = serializers.CharField()
    movements = StockMovementSerializer(many=True)


class RemovedLotSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    part = serializers.IntegerField()
    barcode = serializers.CharField()
    condition = serializers.CharField()
    source = serializers.CharField()
    source_ref = serializers.CharField()
    unit_cost = serializers.CharField()
    note = serializers.CharField()


class ClientConsignmentLineSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    part = serializers.IntegerField()
    part_article = serializers.CharField()
    part_name = serializers.CharField()
    opening = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    receipts = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    taken_for_repair = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    issued_to_orders = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    returned = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    closing = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class ClientConsignmentReportSerializer(serializers.Serializer):
    client = serializers.IntegerField()
    period = serializers.DictField(child=serializers.CharField(allow_null=True))
    opening_balance = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    receipts = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    taken_for_repair = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    issued_to_orders = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    returned = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    closing_balance = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )
    lines = ClientConsignmentLineSerializer(many=True)
    movements_sum = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )


class PurchaseOptionFilterSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=255)
    supplier = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    category = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    package = serializers.CharField(required=False, max_length=80)
    parameter = serializers.SlugField(required=False, max_length=64)
    parameter_min = serializers.CharField(required=False, max_length=65)
    parameter_max = serializers.CharField(required=False, max_length=65)
    parameter_unit = serializers.CharField(required=False, max_length=12)
    parameter_value = serializers.CharField(required=False, max_length=255)


class PurchaseOptionSerializer(serializers.Serializer):
    part = PartSerializer()
    stock = PurchaseStockSerializer(allow_null=True)
    markings = serializers.ListField(child=serializers.CharField())
    vendor_codes = VendorCodeDetailSerializer(many=True)
    parameters = ParameterValueSerializer(many=True)
