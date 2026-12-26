from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import (
    CashDirection,
    CashKind,
    CashTransaction,
    Payment,
    PaymentMethod,
)
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder


def _money(value: Decimal | None) -> str:
    if value is None:
        return "0.00"
    return f"{value:.2f}"


class PaymentSerializer(serializers.ModelSerializer):
    comment = serializers.CharField(source="cash_transaction.comment", read_only=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    cash_transaction_id = serializers.IntegerField(read_only=True)
    user = serializers.IntegerField(source="user_id", read_only=True)
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "amount",
            "method",
            "kind",
            "cash_transaction_id",
            "comment",
            "user",
            "user_name",
            "created_at",
        )
        read_only_fields = fields


class PaymentCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    method = serializers.CharField()
    kind = serializers.CharField()
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class RefundSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    method = serializers.CharField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class PaymentActionResponseSerializer(PaymentSerializer):
    paid = serializers.CharField()
    deposit_applied = serializers.CharField()
    debt = serializers.CharField()

    class Meta(PaymentSerializer.Meta):
        fields = (*PaymentSerializer.Meta.fields, "paid", "deposit_applied", "debt")
        read_only_fields = fields


def payment_action_payload(*, payment: Payment, order: RepairOrder) -> dict:
    money = order_selectors.order_money(order=order)
    data = PaymentSerializer(payment).data
    data["paid"] = _money(money.paid)
    data["deposit_applied"] = _money(money.deposit_applied)
    data["debt"] = _money(money.debt)
    return data


class CashTransactionSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    user = serializers.IntegerField(source="user_id", read_only=True)
    user_name = serializers.CharField(source="user.full_name", read_only=True)
    reverses_id = serializers.IntegerField(read_only=True, allow_null=True)
    reversed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    payment_id = serializers.SerializerMethodField()

    class Meta:
        model = CashTransaction
        fields = (
            "id",
            "direction",
            "kind",
            "amount",
            "method",
            "document_ref",
            "user",
            "user_name",
            "created_at",
            "comment",
            "reverses_id",
            "reversed_by_id",
            "payment_id",
        )
        read_only_fields = fields

    def get_payment_id(self, obj: CashTransaction) -> int | None:
        try:
            return obj.payment.pk
        except Payment.DoesNotExist:
            return None


class CashManualSerializer(serializers.Serializer):
    direction = serializers.CharField()
    kind = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    method = serializers.CharField()
    comment = serializers.CharField()
    document_ref = serializers.CharField(
        max_length=128, required=False, allow_blank=True, default=""
    )

    def validate(self, attrs: dict) -> dict:
        direction = attrs["direction"]
        kind = attrs["kind"]
        if direction not in CashDirection.values:
            raise BusinessRuleViolation(
                "Неизвестное направление кассовой операции",
                code="invalid_cash_direction",
                rule="",
                fields={"direction": ["Выберите приход или расход"]},
            )
        if kind not in (CashKind.OTHER_IN, CashKind.OTHER_OUT):
            raise BusinessRuleViolation(
                "Для ручной операции допустимы только other_in и other_out",
                code="invalid_cash_kind",
                rule="",
                fields={"kind": ["Выберите other_in или other_out"]},
            )
        if kind == CashKind.OTHER_IN and direction != CashDirection.IN:
            raise BusinessRuleViolation(
                "Для other_in направление должно быть «приход»",
                code="invalid_cash_direction",
                rule="",
                fields={"direction": ["Ожидается приход"]},
            )
        if kind == CashKind.OTHER_OUT and direction != CashDirection.OUT:
            raise BusinessRuleViolation(
                "Для other_out направление должно быть «расход»",
                code="invalid_cash_direction",
                rule="",
                fields={"direction": ["Ожидается расход"]},
            )
        if not attrs["comment"].strip():
            raise BusinessRuleViolation(
                "Укажите основание операции",
                code="validation_error",
                rule="",
                fields={"comment": ["Укажите основание операции"]},
            )
        if attrs["method"] not in PaymentMethod.values:
            raise BusinessRuleViolation(
                "Неизвестный способ оплаты",
                code="invalid_payment_method",
                rule="",
                fields={"method": ["Выберите cash, card или transfer"]},
            )
        return attrs


class CashReverseSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class CashShiftReportSerializer(serializers.Serializer):
    revenue = serializers.CharField()
    revenue_by_kind = serializers.DictField(child=serializers.CharField())
    revenue_by_method = serializers.DictField(child=serializers.CharField())
    deposits_on_hand = serializers.CharField()
    expenses = serializers.CharField()
    other_in = serializers.CharField()
    balance = serializers.CharField()
