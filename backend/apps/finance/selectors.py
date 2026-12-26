from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import OuterRef, Q, QuerySet, Subquery, Sum

from apps.finance.models import ZERO_MONEY, CashTransaction, Payment, PaymentKind

if TYPE_CHECKING:
    from apps.trade.models import Sale


@dataclass(frozen=True, slots=True)
class SaleSettlement:
    paid: Decimal
    refunded: Decimal


def sale_settlement(sale: Sale) -> SaleSettlement:
    """BR-49. Сторно отменяет оплату, но не является возвратом товара."""
    amounts = Payment.objects.filter(
        sale=sale,
        cash_transaction__reversed_by__isnull=True,
    ).aggregate(
        incoming=Sum(
            "amount",
            filter=Q(kind__in=[PaymentKind.ADVANCE, PaymentKind.FINAL]),
            default=ZERO_MONEY,
        ),
        refunded=Sum("amount", filter=Q(kind=PaymentKind.REFUND), default=ZERO_MONEY),
    )
    return SaleSettlement(amounts["incoming"] - amounts["refunded"], amounts["refunded"])


def cash_journal() -> QuerySet[CashTransaction]:
    # Обратная операция может быть вне текущего фильтра или на другой странице.
    reversal = CashTransaction.objects.filter(reverses_id=OuterRef("pk")).order_by("pk")
    return CashTransaction.objects.select_related("user", "payment").annotate(
        reversed_by_id=Subquery(reversal.values("pk")[:1])
    )
