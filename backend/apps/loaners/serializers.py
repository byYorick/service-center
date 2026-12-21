from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.loaners.models import (
    DepositAction,
    LoanerIssue,
    LoanerItem,
    LoanerItemState,
    LoanerOrigin,
    LoanerRepair,
    LoanerRepairPart,
    LoanerRepairWork,
    LoanerResolution,
)
from apps.loaners.services import repairs as repairs_service
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.warehouse.models import LotCondition
from apps.warehouse.permissions import user_can_view_cost


def _money(value: Decimal | None) -> str:
    if value is None:
        return "0.00"
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class LoanerCurrentHolderSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    order_number = serializers.CharField()
    client_id = serializers.IntegerField()
    client_name = serializers.CharField()
    due_date = serializers.DateField()
    issue_id = serializers.IntegerField()


class LoanerIssueHistorySerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number", read_only=True)
    deposit_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )

    class Meta:
        model = LoanerIssue
        fields = (
            "id",
            "order_id",
            "order_number",
            "issued_at",
            "due_date",
            "deposit_amount",
            "resolution",
            "resolved_at",
            "condition_on_return",
            "comment",
        )
        read_only_fields = fields


class LoanerItemListSerializer(serializers.ModelSerializer):
    part = serializers.IntegerField(source="part_id", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    part_name = serializers.CharField(source="part.name", read_only=True)
    exchange_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    acquired_cost = serializers.SerializerMethodField()
    invested_cost = serializers.SerializerMethodField()
    current_holder = serializers.SerializerMethodField()
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = LoanerItem
        fields = (
            "id",
            "inventory_no",
            "barcode",
            "part",
            "part_article",
            "part_name",
            "condition",
            "state",
            "exchange_price",
            "acquired_cost",
            "invested_cost",
            "origin",
            "current_holder",
            "overdue",
        )
        read_only_fields = fields

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request is not None else None

    def _pending_issue(self, obj: LoanerItem) -> LoanerIssue | None:
        cached = getattr(obj, "_pending_issue", None)
        if cached is not None:
            return cached if cached is not False else None
        # Prefetch: issues уже могут быть загружены; иначе один запрос.
        for issue in obj.issues.all():
            if issue.resolution == LoanerResolution.PENDING:
                obj._pending_issue = issue  # noqa: SLF001
                return issue
        obj._pending_issue = False  # noqa: SLF001
        return None

    def get_acquired_cost(self, obj: LoanerItem) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(obj.acquired_cost)

    def get_invested_cost(self, obj: LoanerItem) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(obj.invested_cost)

    def get_current_holder(self, obj: LoanerItem) -> dict | None:
        if obj.state != LoanerItemState.AT_CLIENT:
            return None
        issue = self._pending_issue(obj)
        if issue is None:
            return None
        order = issue.order
        return {
            "order_id": order.pk,
            "order_number": order.number,
            "client_id": order.client_id,
            "client_name": order.client.name,
            "due_date": issue.due_date,
            "issue_id": issue.pk,
        }

    def get_overdue(self, obj: LoanerItem) -> bool:
        issue = self._pending_issue(obj)
        if issue is None:
            return False
        return issue.due_date < timezone.localdate()


class LoanerItemDetailSerializer(LoanerItemListSerializer):
    issues = LoanerIssueHistorySerializer(many=True, read_only=True)

    class Meta(LoanerItemListSerializer.Meta):
        fields = (
            *LoanerItemListSerializer.Meta.fields,
            "origin_order_id",
            "serial_number",
            "issues",
        )
        read_only_fields = fields


class LoanerItemCreateSerializer(serializers.Serializer):
    part_id = serializers.IntegerField()
    inventory_no = serializers.CharField(max_length=64)
    serial_number = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=128,
    )
    condition = serializers.ChoiceField(
        choices=LotCondition.choices,
        required=False,
        default=LotCondition.USED,
    )
    exchange_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    acquired_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        required=False,
    )
    origin = serializers.ChoiceField(choices=LoanerOrigin.choices)
    origin_order_id = serializers.IntegerField(required=False, allow_null=True)
    source_lot_id = serializers.IntegerField(required=False, allow_null=True)
    source_warehouse_id = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs: dict) -> dict:
        origin = attrs["origin"]
        if origin != LoanerOrigin.OWN_STOCK and attrs.get("acquired_cost") is None:
            raise serializers.ValidationError(
                {"acquired_cost": ["Обязательное поле"]},
            )
        if origin == LoanerOrigin.OWN_STOCK and attrs.get("source_lot_id") is None:
            raise serializers.ValidationError(
                {"source_lot_id": ["Обязательное поле для own_stock"]},
            )
        if attrs.get("acquired_cost") is None:
            attrs["acquired_cost"] = Decimal("0.00")
        return attrs


class WriteOffSerializer(serializers.Serializer):
    reason = serializers.CharField()


class LoanerIssueSerializer(serializers.ModelSerializer):
    inventory_no = serializers.CharField(source="item.inventory_no", read_only=True)
    barcode = serializers.CharField(source="item.barcode", read_only=True)
    deposit_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )

    class Meta:
        model = LoanerIssue
        fields = (
            "id",
            "item_id",
            "inventory_no",
            "barcode",
            "issued_at",
            "due_date",
            "deposit_amount",
            "resolution",
            "resolved_at",
            "condition_on_return",
            "comment",
        )
        read_only_fields = fields


class LoanerIssueCreateSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    deposit_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )
    due_date = serializers.DateField()
    method = serializers.CharField(required=False, default="cash")


class LoanerReturnSerializer(serializers.Serializer):
    condition_on_return = serializers.ChoiceField(choices=LotCondition.choices)
    deposit_action = serializers.ChoiceField(choices=DepositAction.choices)
    needs_repair = serializers.BooleanField(required=False, default=False)
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class LoanerExchangeSerializer(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class LoanerLostSerializer(serializers.Serializer):
    comment = serializers.CharField()


class LoanerOnHandRowSerializer(serializers.Serializer):
    issue_id = serializers.IntegerField()
    item_id = serializers.IntegerField()
    inventory_no = serializers.CharField()
    client_id = serializers.IntegerField()
    client_name = serializers.CharField()
    order_id = serializers.IntegerField()
    order_number = serializers.CharField()
    issued_at = serializers.DateTimeField()
    due_date = serializers.DateField()
    deposit_amount = serializers.CharField()
    overdue = serializers.BooleanField()


class LoanerRepairPartSerializer(serializers.ModelSerializer):
    lot = serializers.IntegerField(source="lot_id", read_only=True)
    part_article = serializers.CharField(source="lot.part.article", read_only=True)
    part_name = serializers.CharField(source="lot.part.name", read_only=True)
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        read_only=True,
    )
    unit_cost = serializers.SerializerMethodField()

    class Meta:
        model = LoanerRepairPart
        fields = (
            "id",
            "lot",
            "part_article",
            "part_name",
            "quantity",
            "unit_cost",
        )
        read_only_fields = fields

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request is not None else None

    def get_unit_cost(self, obj: LoanerRepairPart) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        if obj.unit_cost is not None:
            return _money(obj.unit_cost)
        # До проведения — preview из партии.
        return _money(obj.lot.unit_cost)


class LoanerRepairWorkSerializer(serializers.ModelSerializer):
    work_type = serializers.IntegerField(source="work_type_id", read_only=True)
    work_type_name = serializers.CharField(source="work_type.name", read_only=True)
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        read_only=True,
    )
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        read_only=True,
    )

    class Meta:
        model = LoanerRepairWork
        fields = (
            "id",
            "work_type",
            "work_type_name",
            "quantity",
            "price",
        )
        read_only_fields = fields


class LoanerRepairListSerializer(serializers.ModelSerializer):
    item = serializers.IntegerField(source="item_id", read_only=True)
    item_inventory_no = serializers.CharField(source="item.inventory_no", read_only=True)
    cost_total = serializers.SerializerMethodField()

    class Meta:
        model = LoanerRepair
        fields = (
            "id",
            "status",
            "item",
            "item_inventory_no",
            "cost_total",
            "created_at",
            "posted_at",
            "voided_at",
        )
        read_only_fields = fields

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request is not None else None

    def get_cost_total(self, obj: LoanerRepair) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(repairs_service.cost_total(repair=obj))


class LoanerRepairDetailSerializer(LoanerRepairListSerializer):
    item_state = serializers.CharField(source="item.state", read_only=True)
    note = serializers.CharField(read_only=True)
    parts = LoanerRepairPartSerializer(many=True, read_only=True)
    works = LoanerRepairWorkSerializer(many=True, read_only=True)
    parts_cost = serializers.SerializerMethodField()
    works_cost = serializers.SerializerMethodField()
    created_by = serializers.IntegerField(source="created_by_id", read_only=True)

    class Meta(LoanerRepairListSerializer.Meta):
        fields = (
            "id",
            "status",
            "item",
            "item_inventory_no",
            "item_state",
            "note",
            "parts",
            "works",
            "parts_cost",
            "works_cost",
            "cost_total",
            "created_at",
            "posted_at",
            "voided_at",
            "created_by",
        )
        read_only_fields = fields

    def get_parts_cost(self, obj: LoanerRepair) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(repairs_service.parts_cost(repair=obj))

    def get_works_cost(self, obj: LoanerRepair) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(repairs_service.works_cost(repair=obj))


class LoanerRepairCreateSerializer(serializers.Serializer):
    item = serializers.IntegerField()
    note = serializers.CharField(required=False, allow_blank=True, default="")


class LoanerRepairNoteSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default="")


class LoanerRepairPartWriteSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
    )


class LoanerRepairWorkWriteSerializer(serializers.Serializer):
    work_type = serializers.IntegerField()
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        required=False,
        default=Decimal("1"),
    )
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        required=False,
    )


def order_money_block(*, order: RepairOrder) -> dict[str, str]:
    totals = order_selectors.order_totals(order=order)
    money = order_selectors.order_money(order=order, totals=totals)
    return {
        "loaner_total": _money(totals.loaner_total),
        "total": _money(totals.total),
        "paid": _money(money.paid),
        "deposit_applied": _money(money.deposit_applied),
        "debt": _money(money.debt),
    }


def serialize_loaner_item(
    item: LoanerItem,
    *,
    request,
    detail: bool = False,
) -> dict:
    qs = LoanerItem.objects.select_related("part", "origin_order").prefetch_related(
        "issues__order__client",
    )
    obj = qs.get(pk=item.pk)
    serializer_cls = LoanerItemDetailSerializer if detail else LoanerItemListSerializer
    return serializer_cls(obj, context={"request": request}).data


def serialize_loaner_issue(issue: LoanerIssue) -> dict:
    obj = LoanerIssue.objects.select_related("item", "order").get(pk=issue.pk)
    return LoanerIssueSerializer(obj).data


def serialize_loaner_repair(repair: LoanerRepair, *, request) -> dict:
    obj = (
        LoanerRepair.objects.select_related("item", "item__part", "created_by")
        .prefetch_related("parts__lot__part", "works__work_type")
        .get(pk=repair.pk)
    )
    return LoanerRepairDetailSerializer(obj, context={"request": request}).data
