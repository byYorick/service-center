"""Давальческий учёт: приход, забор в ремонт, возврат, снятие детали (BR-08..12)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Protocol

from django.db import transaction
from django.utils import timezone

from apps.clients.models import Client, Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    ClientReceipt,
    ClientReceiptItem,
    ClientReceiptStatus,
    LotCondition,
    LotSource,
    MovementKind,
    StockLot,
)
from apps.warehouse.services import stock as stock_service

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.warehouse.models import Part, StorageLocation

logger = logging.getLogger(__name__)


class OrderLike(Protocol):
    """Заказ без импорта apps.orders (AR-03): нужны pk и client."""

    pk: int
    client: Client


@dataclass(frozen=True, slots=True)
class ClientReceiptLineInput:
    part: Part
    quantity: Decimal | str
    client_unit_price: Decimal | str = "0.00"
    condition: str = LotCondition.NEW
    note: str = ""
    location: StorageLocation | None = None


class ConsignmentNotSellable(BusinessRuleViolation):
    """Давальческую деталь нельзя продать (BR-09)."""

    def __init__(self, detail: str = "Давальческую деталь нельзя продать") -> None:
        super().__init__(
            detail,
            code="consignment_not_sellable",
            rule="BR-09",
            fields={"lot": ["Давальческая партия не продаётся"]},
        )


class ForeignPartInOrder(BusinessRuleViolation):
    """Давальческую деталь нельзя списать в чужой заказ (BR-10)."""

    def __init__(self, detail: str = "Нельзя списать деталь другого клиента в заказ") -> None:
        super().__init__(
            detail,
            code="foreign_part_in_order",
            rule="BR-10",
            fields={"lot": ["Партия принадлежит другому клиенту"]},
        )


def _as_money(value: Decimal | str, *, field: str) -> Decimal:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    if amount < Decimal("0"):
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


def _consignment_zone() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.CONSIGNMENT_ZONE)


def _ensure_client_warehouse(*, warehouse: Warehouse, client: Client) -> None:
    if warehouse.kind != WarehouseKind.CLIENT:
        raise BusinessRuleViolation(
            "Операция допустима только для склада клиента",
            code="not_client_warehouse",
            rule="",
            fields={"warehouse": ["Выберите склад клиента"]},
        )
    if warehouse.client_id != client.pk:
        raise BusinessRuleViolation(
            "Склад не принадлежит указанному клиенту",
            code="warehouse_client_mismatch",
            rule="",
            fields={"warehouse": ["Склад другого клиента"]},
        )


def _document_ref_receipt(receipt: ClientReceipt) -> str:
    return f"clientreceipt:{receipt.pk}"


def assert_lot_sellable(*, lot: StockLot) -> None:
    """Заготовка отказа для продаж (BR-09). Вызов — TODO(слой 09)."""
    if lot.source == LotSource.CLIENT:
        logger.info("consignment_not_sellable lot=%s", lot.pk)
        raise ConsignmentNotSellable()


def lot_is_sellable(*, lot: StockLot) -> bool:
    return lot.source != LotSource.CLIENT


def lot_owner_client(*, lot: StockLot) -> Client | None:
    """Владелец давальческой партии по положительным размещениям; иначе None."""
    for placement in stock_selectors.lot_placements(lot, only_positive=True):
        if placement.owner_id is not None:
            return Client.objects.get(pk=placement.owner_id)
    return None


@transaction.atomic
def receive_from_client(
    *,
    client: Client,
    warehouse: Warehouse,
    items: list[ClientReceiptLineInput] | list[dict],
    user: User,
    document_number: str = "",
    document_date: date | None = None,
    comment: str = "",
) -> ClientReceipt:
    """Создаёт проведённый приход: партии source=client, unit_cost=0, owner=client."""
    _ensure_client_warehouse(warehouse=warehouse, client=client)
    if not items:
        raise BusinessRuleViolation(
            "Приход должен содержать хотя бы одну позицию",
            code="receipt_empty",
            rule="",
            fields={"items": ["Добавьте хотя бы одну позицию"]},
        )

    lines = [_normalize_line(item) for item in items]
    receipt = ClientReceipt.objects.create(
        client=client,
        warehouse=warehouse,
        document_number=document_number.strip(),
        date=document_date or timezone.localdate(),
        created_by=user,
        comment=comment.strip(),
        status=ClientReceiptStatus.POSTED,
        posted_at=timezone.now(),
    )
    doc_ref = _document_ref_receipt(receipt)

    for line in lines:
        _post_receipt_line(
            receipt=receipt,
            line=line,
            warehouse=warehouse,
            client=client,
            user=user,
            document_ref=doc_ref,
        )
    return receipt


def _normalize_line(item: ClientReceiptLineInput | dict) -> ClientReceiptLineInput:
    if isinstance(item, ClientReceiptLineInput):
        return item
    return ClientReceiptLineInput(
        part=item["part"],
        quantity=item["quantity"],
        client_unit_price=item.get("client_unit_price", "0.00"),
        condition=item.get("condition", LotCondition.NEW),
        note=item.get("note", ""),
        location=item.get("location"),
    )


def _post_receipt_line(
    *,
    receipt: ClientReceipt,
    line: ClientReceiptLineInput,
    warehouse: Warehouse,
    client: Client,
    user: User,
    document_ref: str,
) -> ClientReceiptItem:
    qty = _as_positive_quantity(line.quantity)
    price = _as_money(line.client_unit_price, field="client_unit_price")
    if line.condition not in LotCondition.values:
        raise BusinessRuleViolation(
            "Неизвестное состояние партии",
            code="invalid_lot_condition",
            rule="",
            fields={"condition": ["Выберите допустимое состояние"]},
        )

    lot = stock_service.create_lot(
        part=line.part,
        condition=line.condition,
        unit_cost=Decimal("0.00"),
        source=LotSource.CLIENT,
        source_ref=document_ref,
        sale_price=None,
        note=line.note.strip(),
    )
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        location=line.location,
        quantity=qty,
        kind=MovementKind.CLIENT_IN,
        document_ref=document_ref,
        user=user,
        owner=client,
        comment=line.note.strip(),
    )
    return ClientReceiptItem.objects.create(
        receipt=receipt,
        part=line.part,
        quantity=qty,
        client_unit_price=price,
        condition=line.condition,
        note=line.note.strip(),
        lot=lot,
    )


@transaction.atomic
def take_for_repair(
    *,
    lot: StockLot,
    quantity: Decimal | str,
    order: OrderLike,
    user: User,
    from_warehouse: Warehouse | None = None,
) -> list:
    """
    Перемещение со склада клиента в зону давальческих без смены владельца (BR-08).
    order — duck-typing (pk, client), без зависимости warehouse→orders (AR-03).
    """
    qty = _as_positive_quantity(quantity)
    if lot.source != LotSource.CLIENT:
        raise BusinessRuleViolation(
            "Забрать в ремонт можно только давальческую партию",
            code="not_consignment_lot",
            rule="BR-08",
            fields={"lot": ["Укажите партию клиента"]},
        )

    client = order.client
    owner = lot_owner_client(lot=lot)
    if owner is None or owner.pk != client.pk:
        raise ForeignPartInOrder(
            "Нельзя забрать в ремонт деталь другого клиента",
        )

    source_wh = from_warehouse or _resolve_from_warehouse(lot=lot, owner=client)
    _ensure_client_warehouse(warehouse=source_wh, client=client)
    zone = _consignment_zone()
    document_ref = f"repairorder:{order.pk}"

    # BR-08: склад меняется, владелец — тот же клиент.
    return stock_service.move(
        lot=lot,
        from_warehouse=source_wh,
        to_warehouse=zone,
        quantity=qty,
        owner=client,
        document_ref=document_ref,
        user=user,
        comment="Забор давальческой в ремонт",
    )


def _resolve_from_warehouse(*, lot: StockLot, owner: Client) -> Warehouse:
    placements = stock_selectors.lot_placements(lot, owner=owner, only_positive=True)
    client_placements = [
        p
        for p in placements
        if Warehouse.objects.filter(pk=p.warehouse_id, kind=WarehouseKind.CLIENT).exists()
    ]
    if not client_placements:
        raise BusinessRuleViolation(
            "Нет остатка партии на складе клиента",
            code="no_client_stock",
            rule="BR-02",
            fields={"lot": ["Нет остатка на складе клиента"]},
        )
    if len(client_placements) > 1:
        raise BusinessRuleViolation(
            "Партия лежит на нескольких складах клиента — укажите from_warehouse",
            code="ambiguous_warehouse",
            rule="",
            fields={"from_warehouse": ["Укажите склад"]},
        )
    return Warehouse.objects.get(pk=client_placements[0].warehouse_id)


@transaction.atomic
def return_to_client(
    *,
    lot: StockLot,
    quantity: Decimal | str,
    warehouse: Warehouse,
    user: User,
    from_warehouse: Warehouse | None = None,
) -> list:
    """
    Возврат из зоны давальческих на склад клиента.
    Физически — перемещение (BR-05); владелец не меняется (BR-08).
    """
    qty = _as_positive_quantity(quantity)
    if lot.source != LotSource.CLIENT:
        raise BusinessRuleViolation(
            "Возвращать можно только давальческую партию",
            code="not_consignment_lot",
            rule="BR-08",
            fields={"lot": ["Укажите партию клиента"]},
        )

    client = warehouse.client
    if client is None:
        raise BusinessRuleViolation(
            "Склад возврата должен быть складом клиента",
            code="not_client_warehouse",
            rule="",
            fields={"warehouse": ["Выберите склад клиента"]},
        )
    _ensure_client_warehouse(warehouse=warehouse, client=client)

    owner = lot_owner_client(lot=lot)
    if owner is None or owner.pk != client.pk:
        raise ForeignPartInOrder("Нельзя вернуть деталь другому клиенту")

    source_wh = from_warehouse or _consignment_zone()
    document_ref = f"client_return:{lot.pk}"

    return stock_service.move(
        lot=lot,
        from_warehouse=source_wh,
        to_warehouse=warehouse,
        quantity=qty,
        owner=client,
        document_ref=document_ref,
        user=user,
        comment="Возврат давальческой клиенту",
    )


@transaction.atomic
def receive_removed_part(
    *,
    order: OrderLike,
    part: Part,
    quantity: Decimal | str,
    warehouse: Warehouse,
    user: User,
    note: str = "",
) -> StockLot:
    """Приход снятой неисправной детали на склад клиента (если клиент её сохраняет)."""
    client = order.client
    _ensure_client_warehouse(warehouse=warehouse, client=client)
    qty = _as_positive_quantity(quantity)
    document_ref = f"repairorder:{order.pk}:removed"

    lot = stock_service.create_lot(
        part=part,
        condition=LotCondition.USED,
        unit_cost=Decimal("0.00"),
        source=LotSource.CLIENT,
        source_ref=document_ref,
        sale_price=None,
        note=note.strip() or "Снятая неисправная деталь",
    )
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity=qty,
        kind=MovementKind.CLIENT_IN,
        document_ref=document_ref,
        user=user,
        owner=client,
        comment=note.strip(),
    )
    return lot
