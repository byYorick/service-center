from __future__ import annotations

from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.loaners.models import (
    DepositAction,
    LoanerIssue,
    LoanerItem,
    LoanerItemState,
    LoanerOrigin,
    LoanerResolution,
)
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.warehouse.models import LotCondition
from apps.warehouse.permissions import user_can_view_cost


def _money(value: Decimal | None) -> str:
    if value is None:
        return "0.00"
    return f"{value:.2f}"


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


class InvestedCostSerializer(serializers.Serializer):
    invested_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
    )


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


def order_money_block(*, order: RepairOrder) -> dict[str, str]:
    money = order_selectors.order_money(order=order)
    totals = order_selectors.order_totals(order=order)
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
