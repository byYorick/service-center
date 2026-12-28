from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.clients.selectors import service_main_warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.amounts import non_negative_money, positive_quantity
from apps.finance.models import CashTransaction
from apps.finance.services import cash as cash_service
from apps.trade.models import Purchase, PurchaseItem, PurchaseStatus
from apps.trade.selectors import purchase_total
from apps.trade.services.charges import breakdown
from apps.trade.services.placements import (
    PlacementInput,
    lock_purchase_items,
    posted_slices,
    receipt_slices,
    replace_locked_placements,
    save_placements,
)
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StorageLocation
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.trade.models import PurchaseRequestItem, Supplier
    from apps.warehouse.models import Part

logger = logging.getLogger(__name__)

_PURCHASE_EXPENSE = "purchase_expense"
_PAYMENT_CASH = "cash"


@dataclass(frozen=True, slots=True)
class PurchaseItemInput:
    part: Part
    condition: str
    quantity: Decimal | str
    unit_cost: Decimal | str
    sale_price: Decimal | str | None = None
    reserved_for_order: RepairOrder | None = None
    request_item: PurchaseRequestItem | None = None
    pack_size: Decimal | str | None = None
    placements: tuple[PlacementInput, ...] = ()


def _document_ref(purchase: Purchase) -> str:
    return f"purchase:{purchase.pk}"


def _ensure_draft(purchase: Purchase) -> None:
    if purchase.status != PurchaseStatus.DRAFT:
        raise BusinessRuleViolation(
            "Проведённый документ неизменяем",
            code="purchase_not_draft",
            rule="AR-08",
            fields={"status": ["Документ уже проведён или отменён"]},
        )


def _ensure_posted(purchase: Purchase) -> None:
    if purchase.status != PurchaseStatus.POSTED:
        raise BusinessRuleViolation(
            "Отменить можно только проведённую закупку",
            code="purchase_not_posted",
            rule="",
            fields={"status": ["Документ не в статусе «проведена»"]},
        )


def _validate_condition(condition: str) -> str:
    if condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )
    return condition


def _normalize_item(item: PurchaseItemInput) -> dict:
    quantity = positive_quantity(item.quantity)
    pack_size = None
    if item.pack_size is not None:
        pack_size = positive_quantity(item.pack_size, field="pack_size")
        if quantity % pack_size:
            raise BusinessRuleViolation(
                "Количество должно соответствовать целому числу упаковок",
                code="purchase_incomplete_pack",
                rule="",
                fields={"pack_size": ["Проверьте размер упаковки и количество"]},
            )
    sale: Decimal | None
    if item.sale_price is None:
        sale = None
    else:
        sale = non_negative_money(item.sale_price, field="sale_price")
    return {
        "part": item.part,
        "condition": _validate_condition(item.condition),
        "quantity": quantity,
        "pack_size": pack_size,
        "unit_cost": non_negative_money(item.unit_cost, field="unit_cost", rule="BR-03"),
        "sale_price": sale,
        "reserved_for_order": item.reserved_for_order,
        "request_item": item.request_item,
        "placements": item.placements,
    }


def _replace_items(*, purchase: Purchase, items: list[PurchaseItemInput]) -> None:
    if not items:
        raise BusinessRuleViolation(
            "Закупка должна содержать хотя бы одну позицию",
            code="purchase_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )
    purchase.items.all().delete()
    for item in items:
        normalized = _normalize_item(item)
        placements = normalized.pop("placements")
        created = PurchaseItem.objects.create(purchase=purchase, **normalized)
        save_placements(item=created, placements=placements)


def _received_at(purchase: Purchase):
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime.combine(purchase.date, time.min), tz)


def _create_lot_and_receive(
    *, landed: Decimal, item: PurchaseItem, purchase: Purchase, user: User
) -> None:
    ref = _document_ref(purchase)
    warehouse = service_main_warehouse()
    lot = stock_service.create_lot(
        part=item.part,
        condition=item.condition,
        unit_cost=landed,
        source=LotSource.PURCHASE,
        source_ref=ref,
        sale_price=item.sale_price,
        received_at=_received_at(purchase),
    )
    for location, quantity in receipt_slices(item=item, warehouse=warehouse):
        stock_service.receive(
            lot=lot,
            warehouse=warehouse,
            location=location,
            quantity=quantity,
            kind=MovementKind.PURCHASE_IN,
            document_ref=ref,
            user=user,
            owner=None,
            comment=f"Закупка #{purchase.pk}",
        )
    item.lot = lot
    item.save(update_fields=["lot", "updated_at"])


def _register_expense(*, purchase: Purchase, user: User) -> CashTransaction | None:
    # BR-32: закупка сразу проводит расход по кассе.
    total = purchase_total(purchase=purchase)
    # amount > 0 в кассе; нулевая сумма — без проводки.
    if total <= Decimal("0"):
        return None
    return cash_service.register(
        direction="out",
        kind=_PURCHASE_EXPENSE,
        amount=total,
        method=_PAYMENT_CASH,
        document_ref=_document_ref(purchase),
        user=user,
        comment=f"Закупка #{purchase.pk}",
    )


def _assert_lots_fully_available(purchase: Purchase) -> None:
    warehouse = service_main_warehouse()
    for item in purchase.items.select_related("lot"):
        if item.lot_id is None:
            raise BusinessRuleViolation(
                "У позиции нет созданной партии",
                code="purchase_item_without_lot",
                rule="",
            )
        balance = stock_selectors.lot_balance(
            item.lot,
            warehouse=warehouse,
            owner=None,
        )
        # Отмена невозможна, если партия уже частично израсходована.
        if balance != item.quantity:
            logger.info(
                "purchase_void_blocked purchase=%s lot=%s balance=%s qty=%s",
                purchase.pk,
                item.lot_id,
                balance,
                item.quantity,
            )
            raise BusinessRuleViolation(
                "Нельзя отменить закупку: партия уже частично израсходована",
                code="purchase_lot_consumed",
                rule="",
                fields={"items": [f"Партия {item.lot_id}: остаток {balance} из {item.quantity}"]},
            )
        for location_id, quantity in posted_slices(purchase=purchase, item=item):
            location = StorageLocation.objects.get(pk=location_id)
            at_address = stock_selectors.lot_balance(
                item.lot,
                warehouse=warehouse,
                owner=None,
                location=location,
            )
            if at_address < quantity:
                raise BusinessRuleViolation(
                    "Нельзя отменить закупку: на адресе приёмки недостаточно остатка",
                    code="purchase_lot_consumed",
                    rule="",
                    fields={
                        "items": [
                            f"Партия {item.lot_id}: на адресе {location.code} "
                            f"остаток {at_address} из {quantity}"
                        ]
                    },
                )


def _reverse_stock(*, purchase: Purchase, user: User) -> None:
    warehouse = service_main_warehouse()
    ref = _document_ref(purchase)
    for item in purchase.items.select_related("lot"):
        slices = posted_slices(purchase=purchase, item=item)
        if not slices:
            stock_service.issue(
                lot=item.lot,
                warehouse=warehouse,
                quantity=item.quantity,
                kind=MovementKind.PURCHASE_IN,
                document_ref=ref,
                user=user,
                owner=None,
                comment=f"Отмена закупки #{purchase.pk}",
            )
            continue
        for location_id, quantity in slices:
            stock_service.issue(
                lot=item.lot,
                warehouse=warehouse,
                location=StorageLocation.objects.get(pk=location_id),
                quantity=quantity,
                kind=MovementKind.PURCHASE_IN,
                document_ref=ref,
                user=user,
                owner=None,
                comment=f"Отмена закупки #{purchase.pk}",
            )


@transaction.atomic
def create_draft(
    *,
    supplier: Supplier,
    user: User,
    items: list[PurchaseItemInput],
    date_value: date | None = None,
    document_number: str = "",
    comment: str = "",
) -> Purchase:
    purchase = Purchase.objects.create(
        supplier=supplier,
        created_by=user,
        date=date_value or timezone.localdate(),
        document_number=document_number.strip(),
        comment=comment.strip(),
        status=PurchaseStatus.DRAFT,
    )
    _replace_items(purchase=purchase, items=items)
    return purchase


@transaction.atomic
def update_draft(
    *,
    charges: dict | None = None,
    purchase: Purchase,
    items: list[PurchaseItemInput] | None = None,
    supplier: Supplier | None = None,
    date_value: date | None = None,
    document_number: str | None = None,
    comment: str | None = None,
) -> Purchase:
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    _ensure_draft(purchase)

    locked_receipt = purchase.items.filter(request_item__isnull=False).exists()
    if locked_receipt and supplier is not None and supplier.pk != purchase.supplier_id:
        raise BusinessRuleViolation(
            "Состав прихода по заявке фиксирован. Оформите новый черновик при необходимости.",
            code="receipt_lines_locked",
            rule="D03",
            status_code=409,
        )
    if locked_receipt and items is not None:
        replace_locked_placements(purchase=purchase, items=items)
        items = None

    if charges:
        for key in ("discount", "freight", "carrier_cost"):
            if key in charges:
                setattr(purchase, key, non_negative_money(charges[key], field=key))
        if "payment_review" in charges:
            purchase.payment_review = charges["payment_review"]
    if supplier is not None:
        purchase.supplier = supplier
    if date_value is not None:
        purchase.date = date_value
    if document_number is not None:
        purchase.document_number = document_number.strip()
    if comment is not None:
        purchase.comment = comment.strip()
    purchase.save()

    if items is not None:
        _replace_items(purchase=purchase, items=items)
    return purchase


@transaction.atomic
def delete_draft(*, purchase: Purchase) -> None:
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    _ensure_draft(purchase)
    # BR-41: удаление черновика документа — только admin; проведённый — через void.
    purchase.items.all().delete()
    purchase.delete()


@transaction.atomic
def post(*, purchase: Purchase, user: User) -> Purchase:
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    _ensure_draft(purchase)

    items = lock_purchase_items(purchase)
    if not items:
        raise BusinessRuleViolation(
            "Нельзя провести закупку без позиций",
            code="purchase_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )

    from apps.trade.services.receipts import prepare_post, reserve_received

    costs = breakdown(purchase)
    if costs["errors"]:
        raise BusinessRuleViolation(
            costs["errors"][0], code="purchase_reconciliation", rule="BR-03"
        )
    landed = {line["id"]: Decimal(line["unit"]) for line in costs["lines"]}
    planned = prepare_post(purchase, items)
    warehouse = service_main_warehouse()
    for item in items:
        _create_lot_and_receive(landed=landed[item.pk], item=item, purchase=purchase, user=user)
        reserve_received(item=item, warehouse=warehouse, planned=planned, user=user)

    cash_txn = _register_expense(purchase=purchase, user=user)
    purchase.status = PurchaseStatus.POSTED
    purchase.posted_at = timezone.now()
    purchase.cash_transaction = cash_txn
    purchase.save(
        update_fields=["status", "posted_at", "cash_transaction", "updated_at"],
    )
    return purchase


@transaction.atomic
def void(*, purchase: Purchase, user: User, reason: str = "") -> Purchase:
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    _ensure_posted(purchase)
    from apps.trade.services.receipts import lock_receipt_requests

    lock_receipt_requests(purchase.items.select_related("request_item"))
    lock_purchase_items(purchase)

    stock_service.lock_lots(purchase.items.values_list("lot_id", flat=True))
    _assert_lots_fully_available(purchase)
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise BusinessRuleViolation(
            "Укажите причину отмены закупки",
            code="purchase_void_reason_required",
            rule="",
            fields={"reason": ["От 1 до 500 символов"]},
        )
    _reverse_stock(purchase=purchase, user=user)

    if purchase.cash_transaction_id is not None:
        # BR-33: обратная кассовая операция.
        cash_service.reverse(
            transaction=purchase.cash_transaction,
            user=user,
            reason=reason,
        )

    purchase.status = PurchaseStatus.VOIDED
    purchase.voided_at = timezone.now()
    purchase.void_reason = reason
    purchase.save(update_fields=["status", "voided_at", "void_reason", "updated_at"])
    return purchase
