"""Розничные продажи: черновик, проведение, отмена, возврат (BR-04, 09, 34–36)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.clients.models import Warehouse
from apps.clients.selectors import service_main_warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.amounts import non_negative_money
from apps.finance.models import ZERO_MONEY, Payment, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.orders.services.numbering import allocate_number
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
from apps.warehouse.models import Part, StockLot

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SaleReturnLineInput:
    sale_item: SaleItem | int
    quantity: Decimal | str


def _document_ref(sale: Sale) -> str:
    return f"sale:{sale.pk}"


def _return_document_ref(sale_return: SaleReturn) -> str:
    return f"salereturn:{sale_return.pk}"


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
        return non_negative_money(price, field="price")
    if lot.sale_price is not None:
        return non_negative_money(lot.sale_price, field="price")
    return non_negative_money(lot.part.sale_price, field="price")


def _manual_allocations(
    *,
    selection: dict[int, Decimal],
    part: Part | None,
    planned: dict[int, Decimal],
    warehouse: Warehouse,
) -> list[stock_service.LotAllocation]:
    lots = StockLot.objects.select_related("part").in_bulk(selection)
    available = dict(
        stock_selectors.filter_lots(
            warehouse=warehouse,
            owner=None,
            available_only=True,
            only_positive=True,
        )
        .filter(pk__in=selection)
        .values_list("pk", "scoped_free")
    )
    allocations = []
    for lot_id, quantity in selection.items():
        lot = lots.get(lot_id)
        if lot is None or (part is not None and lot.part_id != part.pk):
            raise BusinessRuleViolation(
                "Партия не найдена или относится к другой номенклатуре.",
                code="sale_lot_mismatch",
                rule="BR-04",
            )
        assert_lot_sellable(lot=lot)
        free = available.get(lot_id, Decimal("0")) - planned.get(lot_id, Decimal("0"))
        if quantity > free:
            raise BusinessRuleViolation(
                f"Партия {lot.barcode}. С учётом черновика недостаточно свободного остатка "
                f"с подтверждённым допуском. Доступно {max(free, Decimal('0'))}.",
                code="stock_unavailable",
                rule="D02",
                fields={"lot": ["Проверьте количество, резервы, выдачу и карантин"]},
            )
        allocations.append(stock_service.LotAllocation(lot, quantity))
    return allocations


def _check_version(sale: Sale, expected_updated_at: datetime | None) -> None:
    if expected_updated_at is not None and sale.updated_at != expected_updated_at:
        raise BusinessRuleViolation(
            "Продажа изменилась. Проверьте состав и сумму перед повторным подтверждением.",
            code="sale_changed",
            rule="BR-34",
            status_code=409,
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
    discount_dec = non_negative_money(discount, field="discount")
    number = allocate_number(year=timezone.localdate().year)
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
    selection: dict[int, Decimal] | None = None,
) -> list[SaleItem]:
    """BR-04. Один запрос добавляет все выбранные партии или ни одной."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)
    qty = stock_service.positive_quantity(quantity)
    warehouse = service_main_warehouse()
    planned = sale_selectors.planned_quantities(sale)
    if selection is not None:
        if lot or not part or sum(selection.values(), Decimal("0")) != qty:
            raise BusinessRuleViolation(
                "Количество по партиям должно совпадать с количеством позиции.",
                code="sale_allocation_mismatch",
                rule="BR-04",
            )
        for value in selection.values():
            stock_service.positive_quantity(value)
    elif lot is not None:
        selection = {lot.pk: qty}
    if selection:
        allocations = _manual_allocations(
            selection=selection,
            part=part,
            planned=planned,
            warehouse=warehouse,
        )
    elif part is not None:
        allocations = stock_service.pick_lots_fifo(
            part=part,
            warehouse=warehouse,
            quantity=qty,
            owner=None,
            consignment=False,
            planned=planned,
        )
    else:
        raise BusinessRuleViolation(
            "Укажите партию или номенклатуру для FIFO",
            code="lot_or_part_required",
            rule="BR-04",
        )
    sale.save(update_fields=["updated_at"])
    return SaleItem.objects.bulk_create(
        [
            SaleItem(
                sale=sale,
                lot=row.lot,
                quantity=row.quantity,
                price=_resolve_price(lot=row.lot, price=price),
            )
            for row in allocations
        ]
    )


@transaction.atomic
def update_draft(
    *,
    sale: Sale,
    client: Client | None = None,
    clear_client: bool = False,
    date_value: date | None = None,
    discount: Decimal | str | None = None,
    comment: str | None = None,
    expected_updated_at: datetime | None = None,
) -> Sale:
    """Изменить поля черновика продажи (AR-08)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)

    _check_version(sale, expected_updated_at)
    if clear_client:
        sale.client = None
    elif client is not None:
        sale.client = client
    if date_value is not None:
        sale.date = date_value
    if discount is not None:
        sale.discount = non_negative_money(discount, field="discount")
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
    sale.save(update_fields=["updated_at"])


def _issue_items(*, sale: Sale, user: User) -> None:
    warehouse = service_main_warehouse()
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
    warehouse = service_main_warehouse()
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
    expected_updated_at: datetime | None = None,
) -> Sale:
    """Провести продажу: склад + оплата + касса атомарно (BR-34)."""
    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    _ensure_draft(sale)

    _check_version(sale, expected_updated_at)
    if not sale.items.exists():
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
    gross = sale_selectors.sale_items_total(sale=sale)

    returned = SaleReturnItem.objects.filter(sale_return__sale=sale).aggregate(
        amount=Sum(F("quantity") * F("sale_item__price"), default=ZERO_MONEY),
    )["amount"]
    target = sale_selectors.cumulative_refund(
        gross=gross, discount=sale.discount, returned=returned
    )
    refunded = Payment.objects.filter(sale=sale, kind=PaymentKind.REFUND).aggregate(
        amount=Sum("amount", default=ZERO_MONEY),
    )["amount"]
    return target - refunded


def _return_lines(
    sale: Sale,
    items: list[SaleReturnLineInput] | list[dict],
) -> list[tuple[SaleItem, Decimal]]:
    # BR-36. Повторяющиеся строки расходуют один общий лимит возврата.
    quantities: dict[int, Decimal] = {}
    for raw in items:
        line = raw if isinstance(raw, SaleReturnLineInput) else SaleReturnLineInput(**raw)
        item_id = line.sale_item.pk if isinstance(line.sale_item, SaleItem) else line.sale_item
        qty = stock_service.positive_quantity(line.quantity)
        quantities[item_id] = quantities.get(item_id, Decimal("0")) + qty

    originals = sale.items.select_related("lot").filter(pk__in=quantities).in_bulk()
    returned = sale_selectors.returned_quantities(sale)
    normalized = []
    for item_id, qty in quantities.items():
        item = originals.get(item_id)
        if item is None:
            raise BusinessRuleViolation(
                "Позиция не принадлежит этой продаже",
                code="sale_item_mismatch",
                rule="BR-36",
                fields={"items": ["Выберите позиции этой продажи"]},
            )
        available = item.quantity - returned.get(item_id, Decimal("0"))
        if qty > available:
            raise BusinessRuleViolation(
                "Количество возврата превышает проданное",
                code="return_exceeds_sold",
                rule="BR-36",
                fields={"quantity": [f"Доступно к возврату: {available}"]},
            )
        if item.unit_cost is None:
            raise BusinessRuleViolation(
                "У позиции не зафиксирована себестоимость",
                code="sale_item_cost_missing",
                rule="BR-35",
            )
        normalized.append((item, qty))
    return normalized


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

    normalized = _return_lines(sale, items)
    stock_service.lock_lots(item.lot_id for item, _ in normalized)
    sale_return = SaleReturn.objects.create(
        sale=sale,
        created_by=user,
        date=timezone.localdate(),
        comment=comment.strip(),
    )
    ref = _return_document_ref(sale_return)
    warehouse = service_main_warehouse()

    for sale_item, qty in normalized:
        SaleReturnItem.objects.create(
            sale_return=sale_return,
            sale_item=sale_item,
            quantity=qty,
            unit_cost=sale_item.unit_cost,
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
