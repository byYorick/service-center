from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Prefetch,
    Q,
    QuerySet,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, Round

from apps.common.phone import normalize_phone
from apps.finance.models import Payment
from apps.trade.models import (
    Purchase,
    PurchaseItem,
    PurchaseStatus,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    Supplier,
    Teardown,
)

if TYPE_CHECKING:
    from apps.orders.models import RepairOrder

_ZERO = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))
_MONEY = DecimalField(max_digits=12, decimal_places=2)
_MONEY_QUANT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class SaleTotals:
    items_total: Decimal
    discount: Decimal
    total: Decimal
    cost_total: Decimal
    margin: Decimal


def matching_suppliers(
    *, name: str, phone: str = "", exclude_id: int | None = None
) -> QuerySet[Supplier]:
    """Поиск совпадений ничего не изменяет и не запрещает одинаковые названия."""
    matches = Q(name__iexact=name.strip())
    normalized = normalize_phone(phone)
    if normalized:
        matches |= Q(phone=normalized)
    suppliers = Supplier.objects.filter(matches, is_active=True)
    if exclude_id is not None:
        suppliers = suppliers.exclude(pk=exclude_id)
    return suppliers.order_by("name", "pk")


def search_suppliers(
    *,
    query: str = "",
    include_inactive: bool = False,
) -> QuerySet[Supplier]:
    qs = Supplier.objects.all()
    if not include_inactive:
        qs = qs.filter(is_active=True)
    term = (query or "").strip()
    if term:
        qs = qs.filter(
            Q(name__icontains=term) | Q(phone__icontains=term) | Q(contact_person__icontains=term),
        )
    return qs.order_by("name")


def purchase_total(*, purchase: Purchase) -> Decimal:
    """Сумма документа: Σ(quantity × unit_cost), округление только в итоге (CS-14)."""
    line = ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=_MONEY)
    total = purchase.items.annotate(line_total=line).aggregate(
        total=Coalesce(Sum("line_total"), _ZERO)
    )["total"]
    return (
        total.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP) + purchase.freight - purchase.discount
    )


def annotate_purchase_totals(qs: QuerySet[Purchase]) -> QuerySet[Purchase]:
    line = ExpressionWrapper(F("items__quantity") * F("items__unit_cost"), output_field=_MONEY)
    return qs.annotate(
        items_count=Count("items"),
        listed_total=Round(Sum(line, default=_ZERO), precision=2) + F("freight") - F("discount"),
    )


def annotate_sale_totals(qs: QuerySet[Sale]) -> QuerySet[Sale]:
    price = ExpressionWrapper(F("items__quantity") * F("items__price"), output_field=_MONEY)
    cost = ExpressionWrapper(F("items__quantity") * F("items__unit_cost"), output_field=_MONEY)
    return qs.annotate(
        items_count=Count("items"),
        listed_total=Round(Sum(price, default=_ZERO), precision=2) - F("discount"),
        listed_cost=Round(Sum(cost, default=_ZERO), precision=2),
    )


def search_purchases(
    *,
    supplier_id: int | None = None,
    status: str | None = None,
    date_from=None,
    date_to=None,
) -> QuerySet[Purchase]:
    qs = Purchase.objects.select_related("supplier", "created_by").prefetch_related(
        "items__part",
        "items__lot",
        "items__reserved_for_order",
    )
    if supplier_id is not None:
        qs = qs.filter(supplier_id=supplier_id)
    if status is not None:
        qs = qs.filter(status=status)
    if date_from is not None:
        qs = qs.filter(date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(date__lte=date_to)
    return qs.order_by("-date", "-id")


def pending_for_order(*, order: RepairOrder) -> QuerySet[PurchaseItem]:
    """Позиции закупок, зарезервированные под заказ-наряд."""
    return (
        PurchaseItem.objects.filter(reserved_for_order=order)
        .exclude(purchase__status=PurchaseStatus.VOIDED)
        .select_related("purchase", "part", "lot", "reserved_for_order")
        .order_by("purchase__date", "id")
    )


def returned_quantities(sale: Sale) -> dict[int, Decimal]:
    return dict(
        SaleReturnItem.objects.filter(sale_return__sale=sale)
        .order_by()
        .values("sale_item_id")
        .annotate(returned=Sum("quantity"))
        .values_list("sale_item_id", "returned")
    )


def planned_quantities(sale: Sale) -> dict[int, Decimal]:
    return dict(
        sale.items.order_by()
        .values("lot_id")
        .annotate(planned=Sum("quantity"))
        .values_list("lot_id", "planned")
    )


def sale_items_total(*, sale: Sale) -> Decimal:
    """Σ(quantity × price) по позициям продажи."""

    line = ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY)
    total = (
        SaleItem.objects.filter(sale=sale)
        .annotate(line_total=line)
        .aggregate(total=Coalesce(Sum("line_total"), _ZERO))["total"]
    )
    amount = total if isinstance(total, Decimal) else Decimal(str(total))
    return amount.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def cumulative_refund(*, gross: Decimal, discount: Decimal, returned: Decimal) -> Decimal:
    """BR-36. Общая сумма возвратов по продаже с учётом скидки до копейки."""
    if not gross:
        return Decimal("0.00")
    return ((gross - discount) * returned / gross).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def sale_return_amount(*, sale_return: SaleReturn) -> Decimal:
    # Документы создаются последовательно под блокировкой продажи. Поздние возвраты
    # не должны менять сумму ранее напечатанной накладной.
    sale = sale_return.sale
    line = F("quantity") * F("sale_item__price")
    amounts = SaleReturnItem.objects.filter(
        sale_return__sale=sale, sale_return_id__lte=sale_return.pk
    ).aggregate(
        before=Sum(line, filter=Q(sale_return_id__lt=sale_return.pk), default=_ZERO),
        through=Sum(line, default=_ZERO),
    )
    gross = sale_items_total(sale=sale)
    return cumulative_refund(
        gross=gross, discount=sale.discount, returned=amounts["through"]
    ) - cumulative_refund(gross=gross, discount=sale.discount, returned=amounts["before"])


def sale_cost_total(*, sale: Sale) -> Decimal:
    """Σ(quantity × unit_cost); до проведения unit_cost пуст → 0."""
    line = ExpressionWrapper(
        F("quantity") * Coalesce(F("unit_cost"), Value(Decimal("0.00"))),
        output_field=_MONEY,
    )
    total = (
        SaleItem.objects.filter(sale=sale)
        .annotate(line_cost=line)
        .aggregate(total=Coalesce(Sum("line_cost"), _ZERO))["total"]
    )
    amount = total if isinstance(total, Decimal) else Decimal(str(total))
    return amount.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def sale_totals(*, sale: Sale) -> SaleTotals:
    """Выручка, себестоимость и маржа продажи (единообразно с заказами)."""
    items_total = sale_items_total(sale=sale)
    discount = sale.discount
    total = (items_total - discount).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    cost = sale_cost_total(sale=sale)
    return SaleTotals(
        items_total=items_total,
        discount=discount,
        total=total,
        cost_total=cost,
        margin=(total - cost).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP),
    )


def sale_details() -> QuerySet[Sale]:
    return Sale.objects.select_related("client", "created_by").prefetch_related(
        "items__lot__part",
        Prefetch("payments", queryset=Payment.objects.select_related("user")),
        "returns__items",
    )


def search_sales(
    *,
    client_id: int | None = None,
    created_by_id: int | None = None,
    status: str | None = None,
    date_from=None,
    date_to=None,
) -> QuerySet[Sale]:
    qs = Sale.objects.select_related("client", "created_by").prefetch_related(
        "items__lot__part",
    )
    if client_id is not None:
        qs = qs.filter(client_id=client_id)
    if created_by_id is not None:
        qs = qs.filter(created_by_id=created_by_id)
    if status is not None:
        qs = qs.filter(status=status)
    if date_from is not None:
        qs = qs.filter(date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(date__lte=date_to)
    return qs.order_by("-date", "-id")


def search_teardowns(
    *,
    status: str | None = None,
    date_from=None,
    date_to=None,
    source_lot_id: int | None = None,
    source_loaner_item_id: int | None = None,
) -> QuerySet[Teardown]:
    """Список разборок с фильтрами по периоду и источнику (только чтение)."""
    qs = Teardown.objects.select_related(
        "source_lot__part",
        "source_loaner_item__part",
        "created_by",
    ).prefetch_related("items__part", "items__lot")
    if status is not None:
        qs = qs.filter(status=status)
    if date_from is not None:
        qs = qs.filter(date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(date__lte=date_to)
    if source_lot_id is not None:
        qs = qs.filter(source_lot_id=source_lot_id)
    if source_loaner_item_id is not None:
        qs = qs.filter(source_loaner_item_id=source_loaner_item_id)
    return qs.order_by("-date", "-id")
