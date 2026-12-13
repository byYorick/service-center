"""Розничные продажи: черновик, проведение, отмена, возврат (BR-04, 09, 34–36)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import ZERO_MONEY, Payment, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.orders.models import OrderNumberCounter
from apps.trade import selectors as sale_selectors
from apps.trade.models import (
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
    SaleStatus,
)
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import MovementKind
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import assert_lot_sellable

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client
    from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import Part, StockLot

logger = logging.getLogger(__name__)

_MONEY_QUANT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class SaleReturnLineInput:
    sale_item: SaleItem
    quantity: Decimal | str


def _as_money(value: Decimal | str, *, field: str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < ZERO_MONEY:
        raise BusinessRuleViolation(
            "Сумма не может быть отрицательной",
            code="negative_amount",
            rule="",
            fields={field: ["Значение должно быть ≥ 0"]},
        )
    return amount


def _as_positive_quantity(value: Decimal | str) -> Decimal:
    qty = value if isinstance(value, Decimal) else Decimal(str(value))
    if qty <= Decimal("0"):
        raise BusinessRuleViolation(
            "Количество должно быть больше нуля",
            code="non_positive_quantity",
            rule="",
            fields={"quantity": ["Укажите количество больше нуля"]},
        )
    return qty


def _document_ref(sale: Sale) -> str:
    return f"sale:{sale.pk}"


def _return_document_ref(sale_return: SaleReturn) -> str:
    return f"salereturn:{sale_return.pk}"


def _service_main() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def _allocate_number(*, year: int) -> str:
    # Тот же атомарный счётчик, что и у заказ-нарядов (план 09 / BR-13).
    counter, _ = OrderNumberCounter.objects.select_for_update().get_or_create(year=year)
    counter.last_value += 1
    counter.save(update_fields=["last_value"])
    return f"{year}-{counter.last_value:05d}"


def _ensure_draft(sale: Sale) -> None:
    if sale.status != SaleStatus.DRAFT:
        raise BusinessRuleViolation(
            "Проведённый документ неизменяем",
            code="sale_not_draft",
            rule="AR-08",
            fields={"status": ["Документ уже проведён или отменён"]},
        )


def _ensure_posted(sale: Sale) -> None:
    if sale.status != SaleStatus.POSTED:
        raise BusinessRuleViolation(
            "Операция допустима только для проведённой продажи",
            code="sale_not_posted",
            rule="",
            fields={"status": ["Документ не в статусе «проведена»"]},
        )


def _resolve_price(*, lot: StockLot, price: Decimal | str | None) -> Decimal:
    if price is not None:
        return _as_money(price, field="price")
    if lot.sale_price is not None:
        return _as_money(lot.sale_price, field="price")
    return _as_money(lot.part.sale_price, field="price")


def _returned_quantity(*, sale_item: SaleItem) -> Decimal:
    total = SaleReturnItem.objects.filter(sale_item=sale_item).aggregate(
        total=Coalesce(Sum("quantity"), Decimal("0")),
    )["total"]
    return total if isinstance(total, Decimal) else Decimal(str(total))


def _create_item(
    *,
    sale: Sale,
    lot: StockLot,
    quantity: Decimal,
    price: Decimal | str | None,
) -> SaleItem:
    assert_lot_sellable(lot=lot)
    warehouse = _service_main()
    available = stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, available_only=True
    )
    physical = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None)
    if available < quantity and physical > available:
        raise BusinessRuleViolation(
            "Для продажи этой партии недостаточно свободного остатка с подтверждённым допуском.",
            code="stock_unavailable",
            rule="D02",
            fields={"lot": ["Проверьте резервы, выдачу и карантин"]},
        )
    line_price = _resolve_price(lot=lot, price=price)
    return SaleItem.objects.create(
        sale=sale,
        lot=lot,
        quantity=quantity,
        price=line_price,
        unit_cost=None,
    )


@transaction.atomic
def create_draft(
    *,
    user: User,
    client: Client | None = None,
    date_value: date | None = None,
    discount: Decimal | str = "0.00",
    comment: str = "",
) -> Sale:
    discount_dec = _as_money(discount, field="discount")
    number = _allocate_number(year=timezone.localdate().year)
    return Sale.objects.create(
        number=number,
        client=client,
        created_by=user,
        date=date_value or timezone.localdate(),
        discount=discount_dec,
        comment=comment.strip(),
        status=SaleStatus.DRAFT,
    )


@transaction.atomic
def add_item(
    *,
    sale: Sale,
    quantity: Decimal | str,
    lot: StockLot | None = None,
    part: Part | None = None,
    price: Decimal | str | None = None,
) -> list[SaleItem]:
    """Добавить позицию в черновик. Без lot — подбор партий по FIFO (BR-04)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)
    qty = _as_positive_quantity(quantity)
    warehouse = _service_main()

    if lot is not None:
        return [_create_item(sale=sale, lot=lot, quantity=qty, price=price)]

    if part is None:
        raise BusinessRuleViolation(
            "Укажите партию или номенклатуру для FIFO",
            code="lot_or_part_required",
            rule="",
            fields={"lot": ["Укажите партию или номенклатуру"]},
        )

    allocations = stock_service.pick_lots_fifo(
        part=part,
        warehouse=warehouse,
        quantity=qty,
        owner=None,
    )
    created: list[SaleItem] = []
    for allocation in allocations:
        created.append(
            _create_item(
                sale=sale,
                lot=allocation.lot,
                quantity=allocation.quantity,
                price=price,
            )
        )
    return created


@transaction.atomic
def update_draft(
    *,
    sale: Sale,
    client: Client | None = None,
    clear_client: bool = False,
    date_value: date | None = None,
    discount: Decimal | str | None = None,
    comment: str | None = None,
) -> Sale:
    """Изменить поля черновика продажи (AR-08)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)

    if clear_client:
        sale.client = None
    elif client is not None:
        sale.client = client
    if date_value is not None:
        sale.date = date_value
    if discount is not None:
        sale.discount = _as_money(discount, field="discount")
    if comment is not None:
        sale.comment = comment.strip()
    sale.save()
    return sale


@transaction.atomic
def delete_draft(*, sale: Sale) -> None:
    """Удалить черновик. Проведённый — только через void (BR-41)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)
    sale.items.all().delete()
    sale.delete()


@transaction.atomic
def remove_item(*, sale_item: SaleItem) -> None:
    """Удалить позицию черновика."""
    sale = Sale.objects.select_for_update().get(pk=sale_item.sale_id)
    _ensure_draft(sale)
    sale_item = SaleItem.objects.select_for_update().get(pk=sale_item.pk, sale=sale)
    sale_item.delete()


def _issue_items(*, sale: Sale, user: User) -> None:
    warehouse = _service_main()
    ref = _document_ref(sale)
    stock_service.lock_lots(sale.items.values_list("lot_id", flat=True))
    for item in sale.items.select_related("lot"):
        assert_lot_sellable(lot=item.lot)
        # BR-35: снимок себестоимости на момент проведения.
        item.unit_cost = item.lot.unit_cost
        item.save(update_fields=["unit_cost", "updated_at"])
        stock_service.issue(
            lot=item.lot,
            warehouse=warehouse,
            quantity=item.quantity,
            kind=MovementKind.SALE_OUT,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Продажа {sale.number}",
        )


def _restore_stock(*, sale: Sale, user: User, document_ref: str, comment: str) -> None:
    warehouse = _service_main()
    stock_service.lock_lots(sale.items.values_list("lot_id", flat=True))
    lots = StockLot.objects.filter(pk__in=sale.items.values("lot_id"))
    for lot in lots:
        stock_service.restore_issued(
            lot=lot,
            warehouse=warehouse,
            original_kind=MovementKind.SALE_OUT,
            original_ref=_document_ref(sale),
            kind=MovementKind.SALE_RETURN,
            document_ref=document_ref,
            user=user,
            owner=None,
            comment=comment,
        )


def _sale_payment(*, sale: Sale) -> Payment | None:
    return (
        Payment.objects.select_related("cash_transaction")
        .filter(sale=sale, kind__in=(PaymentKind.ADVANCE, PaymentKind.FINAL))
        .order_by("id")
        .first()
    )


@transaction.atomic
def post(
    *,
    sale: Sale,
    user: User,
    method: str = PaymentMethod.CASH,
) -> Sale:
    """Провести продажу: склад + оплата + касса атомарно (BR-34)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)

    items = list(sale.items.select_related("lot", "lot__part"))
    if not items:
        raise BusinessRuleViolation(
            "Нельзя провести продажу без позиций",
            code="sale_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )

    totals = sale_selectors.sale_totals(sale=sale)
    if totals.discount > totals.items_total:
        raise BusinessRuleViolation(
            "Скидка не может превышать сумму позиций",
            code="discount_exceeds_total",
            rule="",
            fields={"discount": ["Уменьшите скидку"]},
        )

    _issue_items(sale=sale, user=user)

    # После фиксации unit_cost пересчитываем итоги с себестоимостью.
    sale.refresh_from_db()
    totals = sale_selectors.sale_totals(sale=sale)
    if totals.total > ZERO_MONEY:
        payments_service.pay_sale(
            sale=sale,
            amount=totals.total,
            method=method,
            user=user,
            comment=f"Продажа {sale.number}",
        )

    sale.status = SaleStatus.POSTED
    sale.posted_at = timezone.now()
    sale.save(update_fields=["status", "posted_at", "updated_at"])
    return sale


@transaction.atomic
def void(*, sale: Sale, user: User, reason: str = "") -> Sale:
    """Отмена проведённой продажи: обратные движения и reverse кассы."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_posted(sale)

    if sale.returns.exists():
        raise BusinessRuleViolation(
            "Нельзя отменить продажу с оформленными возвратами",
            code="sale_has_returns",
            rule="",
            fields={"returns": ["Сначала учтите возвраты"]},
        )

    _restore_stock(
        sale=sale,
        user=user,
        document_ref=_document_ref(sale),
        comment=reason.strip() or f"Отмена продажи {sale.number}",
    )

    payment = _sale_payment(sale=sale)
    if payment is not None:
        # BR-33: обратная кассовая операция, исходная не меняется.
        cash_service.reverse(
            transaction=payment.cash_transaction,
            user=user,
            reason=reason or f"Отмена продажи {sale.number}",
        )

    sale.status = SaleStatus.VOIDED
    sale.voided_at = timezone.now()
    sale.save(update_fields=["status", "voided_at", "updated_at"])
    return sale


def _refund_due(*, sale: Sale) -> Decimal:
    totals = sale_selectors.sale_totals(sale=sale)
    gross = sale_selectors.sale_items_gross(sale=sale)
    if not gross:
        return ZERO_MONEY

    returned = SaleReturnItem.objects.filter(sale_return__sale=sale).aggregate(
        amount=Sum(F("quantity") * F("sale_item__price"), default=ZERO_MONEY),
    )["amount"]
    target = (totals.total * returned / gross).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    refunded = Payment.objects.filter(sale=sale, kind=PaymentKind.REFUND).aggregate(
        amount=Sum("amount", default=ZERO_MONEY),
    )["amount"]
    return target - refunded


@transaction.atomic
def create_return(
    *,
    sale: Sale,
    items: list[SaleReturnLineInput] | list[dict],
    user: User,
    method: str = PaymentMethod.CASH,
    comment: str = "",
) -> SaleReturn:
    """Возврат от покупателя: склад с исходной себестоимостью и деньги (BR-36)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_posted(sale)

    if not items:
        raise BusinessRuleViolation(
            "Возврат должен содержать хотя бы одну позицию",
            code="sale_return_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )

    normalized: list[tuple[SaleItem, Decimal]] = []
    quantities: dict[int, Decimal] = {}
    for raw in items:
        if isinstance(raw, SaleReturnLineInput):
            sale_item_ref = raw.sale_item
            qty_raw = raw.quantity
        else:
            sale_item_ref = raw["sale_item"]
            qty_raw = raw["quantity"]
        qty = _as_positive_quantity(qty_raw)
        item_id = sale_item_ref.pk if isinstance(sale_item_ref, SaleItem) else sale_item_ref
        sale_item = SaleItem.objects.filter(pk=item_id, sale=sale).select_related("lot").first()
        if sale_item is None:
            raise BusinessRuleViolation(
                "Позиция не принадлежит этой продаже",
                code="sale_item_mismatch",
                rule="",
                fields={"items": ["Выберите позиции этой продажи"]},
            )
        if sale_item.pk not in quantities:
            quantities[sale_item.pk] = _returned_quantity(sale_item=sale_item)
        already = quantities[sale_item.pk]
        if already + qty > sale_item.quantity:
            raise BusinessRuleViolation(
                "Количество возврата превышает проданное",
                code="return_exceeds_sold",
                rule="BR-36",
                fields={
                    "quantity": [
                        f"Доступно к возврату: {sale_item.quantity - already}",
                    ]
                },
            )
        if sale_item.unit_cost is None:
            raise BusinessRuleViolation(
                "У позиции не зафиксирована себестоимость",
                code="sale_item_cost_missing",
                rule="BR-35",
            )
        quantities[sale_item.pk] += qty
        normalized.append((sale_item, qty))

    stock_service.lock_lots(item.lot_id for item, _ in normalized)
    sale_return = SaleReturn.objects.create(
        sale=sale,
        created_by=user,
        date=timezone.localdate(),
        comment=comment.strip(),
    )
    ref = _return_document_ref(sale_return)
    warehouse = _service_main()

    for sale_item, qty in normalized:
        unit_cost = sale_item.unit_cost
        assert unit_cost is not None
        SaleReturnItem.objects.create(
            sale_return=sale_return,
            sale_item=sale_item,
            quantity=qty,
            unit_cost=unit_cost,
        )
        stock_service.receive(
            lot=sale_item.lot,
            warehouse=warehouse,
            quantity=qty,
            kind=MovementKind.SALE_RETURN,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Возврат продажи {sale.number}",
        )
    # Считаем накопленный возврат, чтобы дробные количества и скидки сошлись до копейки.
    refund_amount = _refund_due(sale=sale)
    if refund_amount > ZERO_MONEY:
        payments_service.refund_sale(
            sale=sale,
            amount=refund_amount,
            method=method,
            user=user,
            reason=comment or f"Возврат продажи {sale.number}",
        )

    return sale_return
