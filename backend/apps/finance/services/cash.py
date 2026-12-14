"""Единственная точка создания кассовых операций (AR-01)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import Q, QuerySet, Sum
from django.db.models.functions import Coalesce

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import (
    ZERO_MONEY,
    CashDirection,
    CashKind,
    CashTransaction,
    PaymentMethod,
)

if TYPE_CHECKING:
    from apps.accounts.models import User

logger = logging.getLogger(__name__)

# Виды, дающие физический приход/расход кассы. deposit_applied — переклассификация
# залога, на физический остаток не влияет (BR-28).
_PHYSICAL_IN = frozenset(
    {
        CashKind.REPAIR_REVENUE,
        CashKind.SALE_REVENUE,
        CashKind.DEPOSIT_IN,
        CashKind.OTHER_IN,
    }
)
_PHYSICAL_OUT = frozenset(
    {
        CashKind.DEPOSIT_OUT,
        CashKind.PURCHASE_EXPENSE,
        CashKind.OTHER_OUT,
    }
)
_REVENUE_KINDS = frozenset({CashKind.REPAIR_REVENUE, CashKind.SALE_REVENUE})
_DEPOSIT_KINDS = frozenset(
    {
        CashKind.DEPOSIT_IN,
        CashKind.DEPOSIT_OUT,
        CashKind.DEPOSIT_APPLIED,
    }
)


@dataclass(frozen=True, slots=True)
class CashPeriod:
    """Период отбора кассовых операций; границы включительно по created_at."""

    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True, slots=True)
class CashShiftReport:
    revenue: Decimal
    revenue_by_kind: dict[str, Decimal]
    revenue_by_method: dict[str, Decimal]
    deposits_on_hand: Decimal
    expenses: Decimal
    other_in: Decimal
    balance: Decimal


def _as_positive_money(amount: Decimal | str) -> Decimal:
    value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    if value <= ZERO_MONEY:
        raise BusinessRuleViolation(
            "Сумма кассовой операции должна быть больше нуля",
            code="non_positive_amount",
            rule="BR-31",
            fields={"amount": ["Укажите сумму больше нуля"]},
        )
    return value


def _filter_period(qs: QuerySet[CashTransaction], period: CashPeriod | None) -> QuerySet:
    if period is None:
        return qs
    if period.start is not None:
        qs = qs.filter(created_at__gte=period.start)
    if period.end is not None:
        qs = qs.filter(created_at__lte=period.end)
    return qs


def _sum_amount(qs: QuerySet[CashTransaction]) -> Decimal:
    total = qs.aggregate(total=Coalesce(Sum("amount"), ZERO_MONEY))["total"]
    return total if isinstance(total, Decimal) else Decimal(str(total))


def _validate_direction_kind(*, direction: str, kind: str) -> None:
    if direction not in CashDirection.values:
        raise BusinessRuleViolation(
            "Неизвестное направление кассовой операции",
            code="invalid_cash_direction",
            rule="",
            fields={"direction": ["Выберите приход или расход"]},
        )
    if kind not in CashKind.values:
        raise BusinessRuleViolation(
            "Неизвестный вид кассовой операции",
            code="invalid_cash_kind",
            rule="",
            fields={"kind": ["Выберите допустимый вид"]},
        )
    if kind == CashKind.DEPOSIT_APPLIED:
        # Переклассификация: направление фиксируем как расход обязательства по залогу.
        if direction != CashDirection.OUT:
            raise BusinessRuleViolation(
                "Зачёт залога оформляется как расход обязательства",
                code="invalid_cash_direction",
                rule="BR-28",
                fields={"direction": ["Для deposit_applied допустим только out"]},
            )
        return
    # Выручка допускает расход: возврат клиенту (refund) — BR-31.
    if kind in _REVENUE_KINDS:
        return
    if kind in _PHYSICAL_IN and direction != CashDirection.IN:
        raise BusinessRuleViolation(
            "Для этого вида операции направление должно быть «приход»",
            code="invalid_cash_direction",
            rule="",
            fields={"direction": ["Ожидается приход"]},
        )
    if kind in _PHYSICAL_OUT and direction != CashDirection.OUT:
        raise BusinessRuleViolation(
            "Для этого вида операции направление должно быть «расход»",
            code="invalid_cash_direction",
            rule="",
            fields={"direction": ["Ожидается расход"]},
        )


def _validate_method(method: str) -> None:
    if method not in PaymentMethod.values:
        raise BusinessRuleViolation(
            "Неизвестный способ оплаты",
            code="invalid_payment_method",
            rule="",
            fields={"method": ["Выберите cash, card или transfer"]},
        )


@transaction.atomic
def register(
    *,
    direction: str,
    kind: str,
    amount: Decimal | str,
    method: str,
    document_ref: str,
    user: User,
    comment: str = "",
    reverses: CashTransaction | None = None,
) -> CashTransaction:
    """Единственная точка создания кассовой операции."""
    amount_dec = _as_positive_money(amount)
    # Обратная проводка сохраняет kind и меняет direction — пару не валидируем (BR-33).
    if reverses is None:
        _validate_direction_kind(direction=direction, kind=kind)
    _validate_method(method)
    ref = document_ref.strip()
    if not ref:
        raise BusinessRuleViolation(
            "Укажите документ-основание",
            code="document_ref_required",
            rule="",
            fields={"document_ref": ["Обязательное поле"]},
        )

    txn = CashTransaction.objects.create(
        direction=direction,
        kind=kind,
        amount=amount_dec,
        method=method,
        document_ref=ref,
        user=user,
        comment=comment.strip(),
        reverses=reverses,
    )
    logger.info(
        "cash.register id=%s kind=%s amount=%s ref=%s user=%s",
        txn.pk,
        kind,
        amount_dec,
        ref,
        getattr(user, "pk", None),
    )
    return txn


def reverse_manual(
    *,
    transaction: CashTransaction,
    user: User,
    reason: str = "",
) -> CashTransaction:
    if transaction.kind not in (CashKind.OTHER_IN, CashKind.OTHER_OUT):
        raise BusinessRuleViolation(
            "Исправьте кассовую операцию через документ-основание",
            code="cash_document_managed",
            rule="BR-30",
            status_code=409,
        )
    return reverse(transaction=transaction, user=user, reason=reason)


@transaction.atomic
def reverse(
    *,
    transaction: CashTransaction,
    user: User,
    reason: str = "",
) -> CashTransaction:
    """Обратная операция со ссылкой на исходную (BR-33)."""
    original = CashTransaction.objects.select_for_update().get(pk=transaction.pk)
    if original.reverses_id is not None:
        raise BusinessRuleViolation(
            "Нельзя отменить сторно. Оформите новую операцию с указанием основания.",
            code="cash_reversal_not_allowed",
            rule="BR-33",
            status_code=409,
        )
    if CashTransaction.objects.filter(reverses=original).exists():
        raise BusinessRuleViolation(
            "Операция уже отменена обратной проводкой",
            code="cash_already_reversed",
            rule="BR-33",
            fields={"transaction": ["Повторная отмена запрещена"]},
        )

    opposite = CashDirection.IN if original.direction == CashDirection.OUT else CashDirection.OUT
    return register(
        direction=opposite,
        kind=original.kind,
        amount=original.amount,
        method=original.method,
        document_ref=original.document_ref,
        user=user,
        comment=(reason or "Отмена").strip(),
        reverses=original,
    )


def balance(*, period: CashPeriod | None = None) -> Decimal:
    """Баланс кассы: приходы минус расходы по направлению (BR-28).

    deposit_applied исключается: зачёт не двигает наличность, только снимает
    обязательство; сумма остаётся в кассе как невыручка.
    """
    qs = _filter_period(
        CashTransaction.objects.exclude(kind=CashKind.DEPOSIT_APPLIED),
        period,
    )
    incoming = _sum_amount(qs.filter(direction=CashDirection.IN))
    outgoing = _sum_amount(qs.filter(direction=CashDirection.OUT))
    return incoming - outgoing


def revenue(*, period: CashPeriod | None = None) -> Decimal:
    """Выручка за период: только repair_revenue и sale_revenue (BR-29)."""
    qs = _filter_period(CashTransaction.objects.filter(kind__in=_REVENUE_KINDS), period)
    # Приходы минус обратные (direction=out того же kind после reverse).
    incoming = _sum_amount(qs.filter(direction=CashDirection.IN))
    outgoing = _sum_amount(qs.filter(direction=CashDirection.OUT))
    return incoming - outgoing


def _signed(condition: Q):
    incoming = Sum("amount", filter=condition & Q(direction=CashDirection.IN), default=ZERO_MONEY)
    outgoing = Sum("amount", filter=condition & Q(direction=CashDirection.OUT), default=ZERO_MONEY)
    return incoming - outgoing


def deposits_on_hand(*, end: datetime | None = None) -> Decimal:
    """Остаток на конец периода включает залоги, принятые до его начала."""
    qs = CashTransaction.objects.filter(kind__in=_DEPOSIT_KINDS)
    if end is not None:
        qs = qs.filter(created_at__lte=end)
    return qs.aggregate(total=_signed(Q()))["total"]


def shift_report(*, period: CashPeriod | None = None) -> CashShiftReport:
    """Движения за период и остаток залогов на момент его окончания."""
    qs = _filter_period(CashTransaction.objects.all(), period)
    by_kind = {kind: _signed(Q(kind=kind)) for kind in _REVENUE_KINDS}
    by_method = {
        method: _signed(Q(kind__in=_REVENUE_KINDS, method=method))
        for method in PaymentMethod.values
    }
    # Общий запрос исключает расхождение группировок при параллельной оплате.
    totals = qs.aggregate(
        **by_kind,
        **by_method,
        costs=_signed(Q(kind__in=(CashKind.PURCHASE_EXPENSE, CashKind.OTHER_OUT))),
        other=_signed(Q(kind=CashKind.OTHER_IN)),
        balance=_signed(~Q(kind=CashKind.DEPOSIT_APPLIED)),
    )
    return CashShiftReport(
        revenue=sum((totals[kind] for kind in by_kind), ZERO_MONEY),
        revenue_by_kind={kind: totals[kind] for kind in by_kind},
        revenue_by_method={method: totals[method] for method in by_method},
        deposits_on_hand=deposits_on_hand(end=period.end if period else None),
        expenses=-totals["costs"],
        other_in=totals["other"],
        balance=totals["balance"],
    )
