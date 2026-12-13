"""Финансовые отчёты: выручка, маржа, касса, закупки."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, QuerySet, Sum, Value
from django.db.models.functions import Coalesce

from apps.finance.models import CashDirection, CashKind, CashTransaction, Payment, PaymentKind
from apps.finance.services import cash as cash_service
from apps.loaners.models import LoanerIssue, LoanerResolution
from apps.orders.models import OrderPart, OrderStatus, OrderWork, RepairOrder
from apps.reports.selectors.common import (
    ZERO_MONEY,
    ReportPeriod,
    as_aware_bounds,
    filter_created_at,
    filter_date_field,
    money,
)
from apps.trade import selectors as trade_selectors
from apps.trade.models import Purchase, PurchaseStatus, Sale, SaleItem, SaleReturnItem, SaleStatus
from apps.warehouse.models import LotCondition

_MONEY = DecimalField(max_digits=12, decimal_places=2)
_ZERO = Value(Decimal("0.00"), output_field=_MONEY)


@dataclass(frozen=True, slots=True)
class RevenueBreakdown:
    """Выручка за период по направлениям документов + кассовая выручка (BR-29)."""

    works: Decimal
    parts: Decimal
    exchange: Decimal
    sales: Decimal
    order_discounts: Decimal
    document_total: Decimal
    cash_revenue: Decimal  # только repair_revenue + sale_revenue (BR-29)
    cash_repair: Decimal
    cash_sale: Decimal


@dataclass(frozen=True, slots=True)
class MarginDirectionRow:
    direction: str
    revenue: Decimal
    cost: Decimal
    margin: Decimal


@dataclass(frozen=True, slots=True)
class GrossMarginReport:
    directions: list[MarginDirectionRow]
    total_revenue: Decimal
    total_cost: Decimal
    total_margin: Decimal


@dataclass(frozen=True, slots=True)
class CashReport:
    revenue: Decimal
    revenue_by_kind: dict[str, Decimal]
    revenue_by_method: dict[str, Decimal]
    deposits_in: Decimal
    deposits_out: Decimal
    deposits_applied: Decimal
    deposits_on_hand: Decimal
    purchase_expenses: Decimal
    other_in: Decimal
    other_out: Decimal
    balance: Decimal


@dataclass(frozen=True, slots=True)
class PurchaseExpenseSupplierRow:
    supplier_id: int
    supplier_name: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class PurchaseExpensesReport:
    total: Decimal
    by_supplier: list[PurchaseExpenseSupplierRow]


def _issued_orders_qs(*, period: ReportPeriod | None):
    qs = RepairOrder.objects.filter(status=OrderStatus.ISSUED, closed_at__isnull=False)
    if period is not None:
        qs = filter_created_at(qs, period=period, field="closed_at")
    return qs


def _posted_sales_qs(*, period: ReportPeriod | None):
    qs = Sale.objects.filter(status=SaleStatus.POSTED)
    if period is not None:
        qs = filter_date_field(qs, period=period, field="date")
    return qs


def _cash_period(period: ReportPeriod | None) -> cash_service.CashPeriod | None:
    if period is None:
        return None
    start, end = as_aware_bounds(period)
    return cash_service.CashPeriod(start=start, end=end)


def _sum_signed_cash(*, kind: str, period: ReportPeriod | None) -> Decimal:
    qs = filter_created_at(CashTransaction.objects.filter(kind=kind), period=period)
    incoming = qs.filter(direction=CashDirection.IN).aggregate(
        total=Coalesce(Sum("amount"), _ZERO)
    )["total"]
    outgoing = qs.filter(direction=CashDirection.OUT).aggregate(
        total=Coalesce(Sum("amount"), _ZERO)
    )["total"]
    return money(Decimal(str(incoming)) - Decimal(str(outgoing)))


def _order_discounts(orders: QuerySet[RepairOrder]) -> Decimal:
    return money(orders.aggregate(total=Sum("discount", default=ZERO_MONEY))["total"])


def _net_sales_revenue(*, period: ReportPeriod | None) -> Decimal:
    sales = _posted_sales_qs(period=period)
    net = trade_selectors.annotate_sale_totals(sales).aggregate(
        total=Sum("listed_total", default=ZERO_MONEY)
    )["total"]
    # Сумма возврата проведена в Payment с точностью до копейки. Учитываем её в дату возврата.
    refunds = filter_created_at(
        Payment.objects.filter(sale__status=SaleStatus.POSTED, kind=PaymentKind.REFUND),
        period=period,
    ).aggregate(total=Sum("amount", default=ZERO_MONEY))["total"]
    return money(net - refunds)


def _net_sales_cost(*, period: ReportPeriod | None) -> Decimal:
    sales_cost = SaleItem.objects.filter(
        sale_id__in=_posted_sales_qs(period=period).values("pk"),
    ).aggregate(
        total=Sum(
            ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=_MONEY),
            default=ZERO_MONEY,
        )
    )["total"]
    returned_cost = filter_date_field(
        SaleReturnItem.objects.filter(sale_return__sale__status=SaleStatus.POSTED),
        period=period,
        field="sale_return__date",
    ).aggregate(
        total=Sum(
            ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=_MONEY),
            default=ZERO_MONEY,
        )
    )["total"]
    return money(sales_cost - returned_cost)


def revenue(*, period: ReportPeriod | None = None) -> RevenueBreakdown:
    """Выручка: документная разбивка + кассовая (без залогов, BR-29)."""
    orders = _issued_orders_qs(period=period)

    works = OrderWork.objects.filter(order_id__in=orders.values("pk")).aggregate(
        total=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("quantity") * F("price") - F("discount"),
                    output_field=_MONEY,
                )
            ),
            _ZERO,
        )
    )["total"]

    parts = OrderPart.objects.filter(
        order_id__in=orders.values("pk"),
        is_consignment=False,
    ).aggregate(
        total=Coalesce(
            Sum(ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY)),
            _ZERO,
        )
    )["total"]

    exchange_qs = LoanerIssue.objects.filter(resolution=LoanerResolution.EXCHANGED)
    if period is not None:
        exchange_qs = filter_created_at(exchange_qs, period=period, field="resolved_at")
    exchange = exchange_qs.aggregate(total=Coalesce(Sum("item__exchange_price"), _ZERO))["total"]

    sales_net = _net_sales_revenue(period=period)
    discounts = _order_discounts(orders)

    cash_period = _cash_period(period)
    cash_rev = money(cash_service.revenue(period=cash_period))
    cash_repair = _sum_signed_cash(kind=CashKind.REPAIR_REVENUE, period=period)
    cash_sale = _sum_signed_cash(kind=CashKind.SALE_REVENUE, period=period)

    works_m = money(works)
    parts_m = money(parts)
    exchange_m = money(exchange)
    return RevenueBreakdown(
        works=works_m,
        parts=parts_m,
        exchange=exchange_m,
        sales=sales_net,
        order_discounts=discounts,
        document_total=money(works_m + parts_m + exchange_m + sales_net - discounts),
        cash_revenue=cash_rev,
        cash_repair=cash_repair,
        cash_sale=cash_sale,
    )


def gross_margin(*, period: ReportPeriod | None = None) -> GrossMarginReport:
    """Валовая прибыль по направлениям; сумма маржи = общая маржа за период."""
    orders = _issued_orders_qs(period=period)

    works_rev = OrderWork.objects.filter(order_id__in=orders.values("pk")).aggregate(
        total=Coalesce(
            Sum(
                ExpressionWrapper(
                    F("quantity") * F("price") - F("discount"),
                    output_field=_MONEY,
                )
            ),
            _ZERO,
        )
    )["total"]
    works_rev_m = money(works_rev)

    def _parts_for_conditions(conditions: tuple[str, ...]) -> tuple[Decimal, Decimal]:
        qs = OrderPart.objects.filter(
            order_id__in=orders.values("pk"),
            is_consignment=False,
            lot__condition__in=conditions,
        )
        rev = qs.aggregate(
            total=Coalesce(
                Sum(ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY)),
                _ZERO,
            )
        )["total"]
        cost = qs.aggregate(
            total=Coalesce(
                Sum(ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=_MONEY)),
                _ZERO,
            )
        )["total"]
        return money(rev), money(cost)

    parts_new_rev, parts_new_cost = _parts_for_conditions((LotCondition.NEW,))
    parts_used_rev, parts_used_cost = _parts_for_conditions(
        (LotCondition.USED, LotCondition.REFURBISHED)
    )

    exchange_qs = LoanerIssue.objects.filter(resolution=LoanerResolution.EXCHANGED)
    if period is not None:
        exchange_qs = filter_created_at(exchange_qs, period=period, field="resolved_at")
    exchange_agg = exchange_qs.aggregate(
        revenue=Coalesce(Sum("item__exchange_price"), _ZERO),
        cost=Coalesce(Sum(F("item__acquired_cost") + F("item__invested_cost")), _ZERO),
    )
    exchange_rev = money(exchange_agg["revenue"])
    exchange_cost = money(exchange_agg["cost"])

    sales_rev = _net_sales_revenue(period=period)
    sales_cost = _net_sales_cost(period=period)
    discounts = _order_discounts(orders)

    directions = [
        MarginDirectionRow(
            direction="works",
            revenue=works_rev_m,
            cost=ZERO_MONEY,
            margin=works_rev_m,
        ),
        MarginDirectionRow(
            direction="parts_new",
            revenue=parts_new_rev,
            cost=parts_new_cost,
            margin=money(parts_new_rev - parts_new_cost),
        ),
        MarginDirectionRow(
            direction="parts_used",
            revenue=parts_used_rev,
            cost=parts_used_cost,
            margin=money(parts_used_rev - parts_used_cost),
        ),
        MarginDirectionRow(
            direction="exchange",
            revenue=exchange_rev,
            cost=exchange_cost,
            margin=money(exchange_rev - exchange_cost),
        ),
        MarginDirectionRow(
            direction="sales",
            revenue=sales_rev,
            cost=sales_cost,
            margin=money(sales_rev - sales_cost),
        ),
    ]
    if discounts:
        # Общая скидка заказа показана отдельным направлением без перераспределения строк.
        directions.append(
            MarginDirectionRow(
                direction="order_discounts",
                revenue=-discounts,
                cost=ZERO_MONEY,
                margin=-discounts,
            )
        )
    total_revenue = money(sum((d.revenue for d in directions), ZERO_MONEY))
    total_cost = money(sum((d.cost for d in directions), ZERO_MONEY))
    total_margin = money(sum((d.margin for d in directions), ZERO_MONEY))
    return GrossMarginReport(
        directions=directions,
        total_revenue=total_revenue,
        total_cost=total_cost,
        total_margin=total_margin,
    )


def cash_report(*, period: ReportPeriod | None = None) -> CashReport:
    """Касса за смену/период: выручка без залогов, залоги отдельными строками (BR-29)."""
    cash_period = _cash_period(period)
    shift = cash_service.shift_report(period=cash_period)
    return CashReport(
        revenue=money(shift.revenue),
        revenue_by_kind={k: money(v) for k, v in shift.revenue_by_kind.items()},
        revenue_by_method={k: money(v) for k, v in shift.revenue_by_method.items()},
        deposits_in=_sum_signed_cash(kind=CashKind.DEPOSIT_IN, period=period),
        deposits_out=_sum_signed_cash(kind=CashKind.DEPOSIT_OUT, period=period),
        deposits_applied=_sum_signed_cash(kind=CashKind.DEPOSIT_APPLIED, period=period),
        deposits_on_hand=money(shift.deposits_on_hand),
        purchase_expenses=_sum_signed_cash(kind=CashKind.PURCHASE_EXPENSE, period=period),
        other_in=money(shift.other_in),
        other_out=_sum_signed_cash(kind=CashKind.OTHER_OUT, period=period),
        balance=money(shift.balance),
    )


def purchase_expenses(*, period: ReportPeriod | None = None) -> PurchaseExpensesReport:
    """Расходы на закупки за период (проведённые документы)."""
    qs = Purchase.objects.filter(status=PurchaseStatus.POSTED)
    if period is not None:
        qs = filter_date_field(qs, period=period, field="date")

    line = ExpressionWrapper(F("items__quantity") * F("items__unit_cost"), output_field=_MONEY)
    total = qs.aggregate(total=Coalesce(Sum(line), _ZERO))["total"]

    by_supplier_rows = (
        qs.values("supplier_id", "supplier__name")
        .annotate(amount=Coalesce(Sum(line), _ZERO))
        .order_by("supplier__name")
    )
    by_supplier = [
        PurchaseExpenseSupplierRow(
            supplier_id=int(row["supplier_id"]),
            supplier_name=str(row["supplier__name"]),
            amount=money(row["amount"]),
        )
        for row in by_supplier_rows
    ]
    return PurchaseExpensesReport(total=money(total), by_supplier=by_supplier)
