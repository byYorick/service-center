"""Финансовые отчёты: выручка, маржа, касса, закупки."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import (
    DecimalField,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, Round

from apps.finance.models import CashDirection, CashKind, CashTransaction, Payment, PaymentKind
from apps.finance.services import cash as cash_service
from apps.loaners.models import LoanerIssue, LoanerResolution
from apps.orders.models import OrderStatus, OrderWork, RepairOrder
from apps.reports.selectors.common import (
    ZERO_MONEY,
    ReportPeriod,
    as_aware_bounds,
    date_bounds,
    filter_created_at,
    filter_date_field,
    money,
)
from apps.trade import selectors as trade_selectors
from apps.trade.models import (
    Purchase,
    PurchaseItem,
    PurchaseStatus,
    Sale,
    SaleReturnItem,
    SaleStatus,
)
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
    cash_refunds: Decimal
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
    sales_cost = trade_selectors.annotate_sale_totals(_posted_sales_qs(period=period)).aggregate(
        total=Sum("listed_cost", default=ZERO_MONEY)
    )["total"]
    # Считаем накопленную себестоимость возвратов отдельно по каждой продаже.
    # Тогда возвраты в разные дни не дублируют пограничную копейку.
    returns = SaleReturnItem.objects.filter(sale_return__sale__status=SaleStatus.POSTED)
    start, end = date_bounds(period)
    if end is not None:
        returns = returns.filter(sale_return__date__lte=end)

    line = F("quantity") * F("unit_cost")
    rows = (
        returns.order_by().values("sale_return__sale_id").annotate(through_cost=Round(Sum(line), 2))
    )
    if start is not None:
        before = Q(sale_return__date__lt=start)
        rows = rows.annotate(prior_cost=Round(Sum(line, filter=before, default=_ZERO), 2))
        delta = F("through_cost") - F("prior_cost")
    else:
        delta = F("through_cost")
    returned = rows.aggregate(total=Sum(delta, default=ZERO_MONEY))["total"]
    return money(sales_cost - returned)


@dataclass(frozen=True)
class _RepairAmounts:
    works: Decimal
    parts_new: Decimal
    parts_used: Decimal
    cost_new: Decimal
    cost_used: Decimal


def _repair_amounts(orders: QuerySet[RepairOrder]) -> _RepairAmounts:
    # BR-18. Сначала округляем итог каждого заказа. Разность накопленных
    # итогов распределяет пограничную копейку между работами и частями.
    # Работы считаем отдельно, чтобы соединение с деталями не умножало строки.
    works = (
        OrderWork.objects.filter(order_id=OuterRef("pk"))
        .values("order_id")
        .annotate(amount=Sum(F("quantity") * F("price") - F("discount")))
        .values("amount")
    )
    own = Q(parts__is_consignment=False)
    new = own & Q(parts__lot__condition=LotCondition.NEW)
    price = F("parts__quantity") * F("parts__price")
    cost = F("parts__quantity") * F("parts__unit_cost")
    rows = (
        orders.order_by()
        .values("pk")
        .annotate(
            labor=Coalesce(Subquery(works, output_field=_MONEY), _ZERO),
            new_price=Sum(price, filter=new, default=_ZERO),
            all_price=Sum(price, filter=own, default=_ZERO),
            new_cost=Sum(cost, filter=new, default=_ZERO),
            all_cost=Sum(cost, filter=own, default=_ZERO),
        )
    )
    totals = rows.aggregate(
        labor_sum=Sum(Round(F("labor"), 2)),
        with_new=Sum(Round(F("labor") + F("new_price"), 2)),
        with_all=Sum(Round(F("labor") + F("all_price"), 2)),
        cost_new=Sum(Round(F("new_cost"), 2)),
        cost_all=Sum(Round(F("all_cost"), 2)),
    )
    labor = money(totals["labor_sum"])
    with_new = money(totals["with_new"])
    cost_new = money(totals["cost_new"])
    return _RepairAmounts(
        works=labor,
        parts_new=with_new - labor,
        parts_used=money(totals["with_all"]) - with_new,
        cost_new=cost_new,
        cost_used=money(totals["cost_all"]) - cost_new,
    )


def revenue(*, period: ReportPeriod | None = None) -> RevenueBreakdown:
    """Выручка: документная разбивка + кассовая (без залогов, BR-29)."""
    orders = _issued_orders_qs(period=period)

    repairs = _repair_amounts(orders)
    exchange_qs = LoanerIssue.objects.filter(resolution=LoanerResolution.EXCHANGED)
    if period is not None:
        exchange_qs = filter_created_at(exchange_qs, period=period, field="resolved_at")
    exchange = exchange_qs.aggregate(total=Coalesce(Sum("item__exchange_price"), _ZERO))["total"]

    sales_net = _net_sales_revenue(period=period)
    discounts = _order_discounts(orders)

    cash_period = _cash_period(period)
    cash_rev = money(cash_service.revenue(period=cash_period))
    refunds = filter_created_at(
        CashTransaction.objects.filter(
            kind__in=[CashKind.REPAIR_REVENUE, CashKind.SALE_REVENUE], direction=CashDirection.OUT
        ),
        period=period,
    ).aggregate(amount=Sum("amount", default=ZERO_MONEY))["amount"]
    cash_repair = _sum_signed_cash(kind=CashKind.REPAIR_REVENUE, period=period)
    cash_sale = _sum_signed_cash(kind=CashKind.SALE_REVENUE, period=period)

    works_m = repairs.works
    parts_m = repairs.parts_new + repairs.parts_used
    exchange_m = money(exchange)
    return RevenueBreakdown(
        works=works_m,
        parts=parts_m,
        exchange=exchange_m,
        sales=sales_net,
        order_discounts=discounts,
        document_total=money(works_m + parts_m + exchange_m + sales_net - discounts),
        cash_revenue=cash_rev,
        cash_refunds=money(refunds),
        cash_repair=cash_repair,
        cash_sale=cash_sale,
    )


def gross_margin(*, period: ReportPeriod | None = None) -> GrossMarginReport:
    """Валовая прибыль по направлениям; сумма маржи = общая маржа за период."""
    orders = _issued_orders_qs(period=period)

    repairs = _repair_amounts(orders)
    works_rev_m = repairs.works
    parts_new_rev, parts_new_cost = repairs.parts_new, repairs.cost_new
    parts_used_rev, parts_used_cost = repairs.parts_used, repairs.cost_used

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

    # BR-32. В кассу попадает одна округлённая сумма на каждую закупку.
    amounts = (
        PurchaseItem.objects.filter(purchase_id=OuterRef("pk"))
        .values("purchase_id")
        .annotate(amount=Round(Sum(F("quantity") * F("unit_cost")), 2))
        .values("amount")
    )
    by_supplier_rows = (
        qs.values("supplier_id", "supplier__name")
        .annotate(
            amount=Sum(
                Subquery(amounts, output_field=_MONEY) + F("freight") - F("discount"), default=_ZERO
            )
        )
        .order_by("supplier__name", "supplier_id")
    )
    by_supplier = [
        PurchaseExpenseSupplierRow(
            supplier_id=int(row["supplier_id"]),
            supplier_name=str(row["supplier__name"]),
            amount=money(row["amount"]),
        )
        for row in by_supplier_rows
    ]
    return PurchaseExpensesReport(
        total=sum((row.amount for row in by_supplier), ZERO_MONEY), by_supplier=by_supplier
    )
