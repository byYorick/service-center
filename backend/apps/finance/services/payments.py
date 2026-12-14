"""Оплаты по заказам/продажам и зачёт залога (BR-19, BR-28, BR-30, BR-31, BR-49)."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import TYPE_CHECKING, Protocol

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import (
    ZERO_MONEY,
    CashDirection,
    CashKind,
    Payment,
    PaymentKind,
    PaymentMethod,
)
from apps.finance.services import cash as cash_service
from apps.orders import selectors as order_selectors

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.trade.models import Sale

logger = logging.getLogger(__name__)


class DepositIssue(Protocol):
    """Минимальный контракт выдачи подмены для зачёта залога (слой 10)."""

    pk: int
    deposit_amount: Decimal


def _as_positive_money(
    amount: Decimal | str,
    *,
    field: str = "amount",
    rule: str = "BR-31",
) -> Decimal:
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    if value <= ZERO_MONEY:
        raise BusinessRuleViolation(
            "Сумма должна быть больше нуля",
            code="non_positive_amount",
            rule=rule,
            fields={field: ["Укажите сумму больше нуля"]},
        )
    return value


def _validate_method(method: str) -> None:
    if method not in PaymentMethod.values:
        raise BusinessRuleViolation(
            "Неизвестный способ оплаты",
            code="invalid_payment_method",
            rule="",
            fields={"method": ["Выберите cash, card или transfer"]},
        )


def _ensure_not_overpay(
    *,
    order: RepairOrder,
    extra: Decimal,
) -> None:
    # BR-31: оплаты + зачтённые залоги не превышают сумму заказа.
    totals = order_selectors.order_money(order=order)
    if totals.paid + totals.deposit_applied + extra > totals.total:
        logger.info(
            "order_overpay blocked order=%s paid=%s deposit=%s extra=%s total=%s",
            order.pk,
            totals.paid,
            totals.deposit_applied,
            extra,
            totals.total,
        )
        raise BusinessRuleViolation(
            "Сумма оплат не может превышать сумму заказа",
            code="order_overpay",
            rule="BR-31",
            fields={"amount": ["Уменьшите сумму или оформите возврат"]},
        )


def _ensure_sale_not_overpay(
    *,
    sale: Sale,
    extra: Decimal,
) -> None:
    # BR-49: Σ(advance, final) − Σ(refund) + extra не превышает Sale.total.
    from apps.trade import selectors as sale_selectors

    totals = sale_selectors.sale_totals(sale=sale)
    paid = _sale_paid(sale=sale)
    if paid + extra > totals.total:
        logger.info(
            "sale_overpay blocked sale=%s paid=%s extra=%s total=%s",
            sale.pk,
            paid,
            extra,
            totals.total,
        )
        raise BusinessRuleViolation(
            "Сумма оплат не может превышать сумму продажи",
            code="sale_overpay",
            rule="BR-49",
            fields={"amount": ["Уменьшите сумму или оформите возврат"]},
        )


def _lock_order_payments(*, order: RepairOrder, kind: str) -> RepairOrder:
    from apps.orders.models import RepairOrder as RepairOrderModel

    locked = RepairOrderModel.objects.select_for_update().get(pk=order.pk)
    # BR-20. После выдачи допускается только погашение зафиксированного долга.
    if locked.closed_at is not None and not (locked.issued_with_debt and kind == PaymentKind.FINAL):
        raise BusinessRuleViolation(
            "Заказ уже выдан. Доступна только доплата по долгу, отмеченному при выдаче.",
            code="order_closed",
            rule="BR-20",
            status_code=409,
        )
    # Блокируем существующие оплаты заказа до пересчёта долга (AR-05).
    list(Payment.objects.select_for_update().filter(order=locked))
    return locked


@transaction.atomic
def pay_order(
    *,
    order: RepairOrder,
    amount: Decimal | str,
    method: str,
    kind: str,
    user: User,
    comment: str = "",
) -> Payment:
    """Принять аванс или доплату: Payment + ровно одна проводка repair_revenue (BR-30)."""
    if kind not in (PaymentKind.ADVANCE, PaymentKind.FINAL):
        raise BusinessRuleViolation(
            "Для приёма оплаты допустимы только аванс и доплата",
            code="invalid_payment_kind",
            rule="",
            fields={"kind": ["Выберите advance или final"]},
        )
    amount_dec = _as_positive_money(amount)
    _validate_method(method)
    order = _lock_order_payments(order=order, kind=kind)
    _ensure_not_overpay(order=order, extra=amount_dec)

    txn = cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount=amount_dec,
        method=method,
        document_ref=f"order:{order.pk}",
        user=user,
        comment=comment,
    )
    payment = Payment.objects.create(
        order=order,
        amount=amount_dec,
        method=method,
        kind=kind,
        cash_transaction=txn,
        user=user,
    )
    return payment


@transaction.atomic
def refund_order(
    *,
    order: RepairOrder,
    amount: Decimal | str,
    method: str,
    user: User,
    reason: str = "",
) -> Payment:
    """Возврат клиенту: Payment kind=refund + расход repair_revenue (BR-31)."""
    amount_dec = _as_positive_money(amount)
    _validate_method(method)
    order = _lock_order_payments(order=order, kind=PaymentKind.REFUND)
    paid = order_selectors.order_paid(order=order)
    if amount_dec > paid:
        raise BusinessRuleViolation(
            "Сумма возврата не может превышать принятые оплаты",
            code="refund_exceeds_paid",
            rule="BR-31",
            fields={"amount": [f"Доступно к возврату: {paid}"]},
        )

    txn = cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.REPAIR_REVENUE,
        amount=amount_dec,
        method=method,
        document_ref=f"order:{order.pk}",
        user=user,
        comment=reason or "Возврат клиенту",
    )
    return Payment.objects.create(
        order=order,
        amount=amount_dec,
        method=method,
        kind=PaymentKind.REFUND,
        cash_transaction=txn,
        user=user,
    )


def _lock_sale_payments(*, sale: Sale) -> Sale:
    from apps.trade.models import Sale as SaleModel

    locked = SaleModel.objects.select_for_update().get(pk=sale.pk)
    list(Payment.objects.select_for_update().filter(sale=locked))
    return locked


def _sale_payment_sum(*, sale: Sale, kinds: tuple[str, ...]) -> Decimal:
    from django.db.models import Sum
    from django.db.models.functions import Coalesce

    total = Payment.objects.filter(sale=sale, kind__in=kinds).aggregate(
        total=Coalesce(Sum("amount"), ZERO_MONEY),
    )["total"]
    return total if isinstance(total, Decimal) else Decimal(str(total))


def _sale_paid(*, sale: Sale) -> Decimal:
    incoming = _sale_payment_sum(sale=sale, kinds=(PaymentKind.ADVANCE, PaymentKind.FINAL))
    refunds = _sale_payment_sum(sale=sale, kinds=(PaymentKind.REFUND,))
    return incoming - refunds


@transaction.atomic
def pay_sale(
    *,
    sale: Sale,
    amount: Decimal | str,
    method: str,
    user: User,
    comment: str = "",
    kind: str = PaymentKind.FINAL,
) -> Payment:
    """Оплата продажи: Payment + ровно одна проводка sale_revenue (BR-30, BR-49)."""
    if kind not in (PaymentKind.ADVANCE, PaymentKind.FINAL):
        raise BusinessRuleViolation(
            "Для оплаты продажи допустимы только аванс и доплата",
            code="invalid_payment_kind",
            rule="",
            fields={"kind": ["Выберите advance или final"]},
        )
    amount_dec = _as_positive_money(amount, rule="BR-49")
    _validate_method(method)
    sale = _lock_sale_payments(sale=sale)
    _ensure_sale_not_overpay(sale=sale, extra=amount_dec)

    txn = cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.SALE_REVENUE,
        amount=amount_dec,
        method=method,
        document_ref=f"sale:{sale.pk}",
        user=user,
        comment=comment,
    )
    return Payment.objects.create(
        sale=sale,
        order=None,
        amount=amount_dec,
        method=method,
        kind=kind,
        cash_transaction=txn,
        user=user,
    )


@transaction.atomic
def refund_sale(
    *,
    sale: Sale,
    amount: Decimal | str,
    method: str,
    user: User,
    reason: str = "",
) -> Payment:
    """Возврат денег по продаже: Payment kind=refund + расход sale_revenue (BR-49).

    Положительная сумма уменьшает paid = Σ(advance, final) − Σ(refund).
    """
    amount_dec = _as_positive_money(amount, rule="BR-49")
    _validate_method(method)
    sale = _lock_sale_payments(sale=sale)
    paid = _sale_paid(sale=sale)
    if amount_dec > paid:
        raise BusinessRuleViolation(
            "Сумма возврата не может превышать принятые оплаты",
            code="refund_exceeds_paid",
            rule="BR-49",
            fields={"amount": [f"Доступно к возврату: {paid}"]},
        )

    txn = cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.SALE_REVENUE,
        amount=amount_dec,
        method=method,
        document_ref=f"sale:{sale.pk}",
        user=user,
        comment=reason or "Возврат покупателю",
    )
    return Payment.objects.create(
        sale=sale,
        order=None,
        amount=amount_dec,
        method=method,
        kind=PaymentKind.REFUND,
        cash_transaction=txn,
        user=user,
    )


@transaction.atomic
def apply_deposit(
    *,
    issue: DepositIssue,
    order: RepairOrder,
    user: User,
    amount: Decimal | None = None,
) -> Payment:
    """Зачёт залога в оплату заказа: deposit_applied, не выручка (BR-28).

    При обмене можно зачесть часть залога.
    """
    amount_dec = _as_positive_money(
        issue.deposit_amount if amount is None else amount, field="deposit_amount"
    )
    if amount_dec > issue.deposit_amount:
        raise BusinessRuleViolation(
            "Сумма зачёта превышает внесённый залог",
            code="deposit_application_exceeds_deposit",
            rule="BR-28",
            fields={"deposit_amount": ["Укажите сумму в пределах внесённого залога"]},
        )
    order = _lock_order_payments(order=order, kind=PaymentKind.DEPOSIT_APPLIED)
    _ensure_not_overpay(order=order, extra=amount_dec)

    # Способ формальный: деньги уже в кассе с deposit_in; метод не меняет выручку.
    txn = cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.DEPOSIT_APPLIED,
        amount=amount_dec,
        method=PaymentMethod.CASH,
        document_ref=f"loanerissue:{issue.pk}",
        user=user,
        comment=f"Зачёт залога по заказу {order.number}",
    )
    return Payment.objects.create(
        order=order,
        amount=amount_dec,
        method=PaymentMethod.CASH,
        kind=PaymentKind.DEPOSIT_APPLIED,
        cash_transaction=txn,
        user=user,
    )
