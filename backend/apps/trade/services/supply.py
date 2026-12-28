from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.orders.models import RepairOrder
from apps.orders.services.requirements import ACTIVE_STATUSES
from apps.trade.models import (
    OfferCurrency,
    PurchaseRequest,
    PurchaseRequestItem,
    PurchaseRequestStatus,
    Supplier,
    SupplierOffer,
)
from apps.trade.services.offers import is_fresh, procurement_error, round_quantity
from apps.trade.supply_selectors import current_deliveries, need_balances, with_receipt_totals
from apps.warehouse.services.stock import positive_quantity

ZERO = Decimal("0")


def _make_items(request, rows):
    items = []
    for row in rows:
        part, need, offer = row["part"], row.get("requirement"), row.get("offer")
        qty = positive_quantity(row["quantity"])
        if not part.is_active or (need and need.part_id != part.pk):
            raise procurement_error("Номенклатура не соответствует потребности или деактивирована.")
        if offer and (offer.part_id != part.pk or offer.supplier_id != request.supplier_id):
            raise procurement_error("Предложение относится к другому товару или поставщику.")
        if offer:
            qty = positive_quantity(round_quantity(qty, offer))
        items.append(
            PurchaseRequestItem(
                request=request,
                part=part,
                requirement=need,
                offer=offer,
                quantity=qty,
                quoted_price=offer.unit_price if offer else None,
                quoted_currency=offer.currency if offer else "",
            )
        )
    return items


@transaction.atomic
def create_request(*, supplier, expected_on, comment, items, user):
    if not supplier.is_active:
        raise procurement_error("Поставщик деактивирован.")
    if not items:
        raise procurement_error("Добавьте позиции заявки.", status=400)
    checked = [line for line in items if "expected_shortage" in line]
    if checked:
        from apps.orders.requirement_selectors import with_reservations

        if len(items) != 1 or not checked[0].get("requirement"):
            raise procurement_error("Для ремонта выберите одну потребность.")
        line = checked[0]
        need = line["requirement"]
        lock_orders([need.order_id])
        need.refresh_from_db()
        with_reservations([need])
        if (
            need.cancelled_at
            or need.order.status not in ACTIVE_STATUSES
            or need.shortage <= ZERO
            or need.shortage != line["expected_shortage"]
            or any(r["draft"] for r in need.requests)
        ):
            raise procurement_error("Обеспечение изменилось. Сверьте потребность и заявки заново.")
    request = PurchaseRequest.objects.create(
        supplier=supplier,
        expected_on=expected_on,
        comment=comment.strip(),
        date=timezone.localdate(),
        created_by=user,
    )
    PurchaseRequestItem.objects.bulk_create(_make_items(request, items))
    return request


@transaction.atomic
def revise_request(
    *,
    request: PurchaseRequest,
    supplier: Supplier,
    expected_on: Date,
    comment: str,
    items: list[dict],
    revision: datetime,
) -> PurchaseRequest:
    request = locked_requests([request.pk])[0]
    if request.status != PurchaseRequestStatus.DRAFT or revision != request.updated_at:
        raise procurement_error("Заявка уже изменена. Обновите список.", code="request_changed")
    if not supplier.is_active or not items:
        raise procurement_error("Выберите действующего поставщика и добавьте позиции.")
    request.supplier = supplier
    request.expected_on = expected_on
    request.comment = comment.strip()
    lines = _make_items(request, items)
    request.save(update_fields=["supplier", "expected_on", "comment", "updated_at"])
    request.items.all().delete()
    PurchaseRequestItem.objects.bulk_create(lines)
    return request


def locked_requests(ids):
    return list(PurchaseRequest.objects.select_for_update().filter(pk__in=ids).order_by("pk"))


def lock_orders(ids):
    list(RepairOrder.objects.select_for_update().filter(pk__in=ids).order_by("pk"))


@transaction.atomic
def confirm_request(request: PurchaseRequest, revision: datetime | None = None) -> PurchaseRequest:
    request = locked_requests([request.pk])[0]
    if revision is not None and revision != request.updated_at:
        raise procurement_error("Заявка уже изменена. Обновите список.", code="request_changed")
    if request.status != PurchaseRequestStatus.DRAFT:
        raise procurement_error("Подтверждается только черновик заявки.")
    if not request.supplier.is_active or request.expected_on < timezone.localdate():
        raise procurement_error("Укажите активного поставщика и актуальную дату доставки.")
    rows = list(request.items.select_related("requirement"))
    list(
        SupplierOffer.objects.select_for_update()
        .filter(pk__in=[row.offer_id for row in rows if row.offer_id])
        .order_by("pk")
    )
    lock_orders(row.requirement.order_id for row in rows if row.requirement_id)
    rows = list(request.items.select_related("part", "requirement__order", "offer__supplier"))
    needs = {row.requirement_id: row.requirement for row in rows if row.requirement_id}
    balances = need_balances(needs.values())
    booked = {}
    for item in current_deliveries().filter(requirement_id__in=needs):
        booked[item.requirement_id] = booked.get(item.requirement_id, ZERO) + max(
            ZERO,
            item.coverage - item.received,
        )
    for row in rows:
        if not row.part.is_active:
            raise procurement_error("Номенклатура деактивирована.")
        if row.offer_id:
            _check_quote(row, request.supplier_id)
        if row.requirement_id:
            need = needs[row.requirement_id]
            if need.cancelled_at or need.order.status not in ACTIVE_STATUSES:
                raise procurement_error("Эта потребность закрыта или отменена.")
            remaining = need.quantity - balances[need.pk] - booked.get(need.pk, ZERO)
            if remaining <= 0:
                raise procurement_error(
                    "Потребность уже покрыта запасом или подтверждённой заявкой."
                )
            row.coverage = min(row.quantity, remaining)
            booked[need.pk] = booked.get(need.pk, ZERO) + row.coverage
    PurchaseRequestItem.objects.bulk_update(rows, ["coverage"])
    request.status = PurchaseRequestStatus.CONFIRMED
    request.confirmed_at = timezone.now()
    request.save(update_fields=["status", "confirmed_at", "updated_at"])
    return request


def _check_quote(row, supplier_id):
    offer = row.offer
    if offer.part_id != row.part_id or offer.supplier_id != supplier_id or not is_fresh(offer):
        raise procurement_error("Проверьте актуальность предложения поставщика.")
    if round_quantity(row.quantity, offer) != row.quantity:
        raise procurement_error(
            "Изменилась упаковка или кратность. Проверьте количество в черновике."
        )
    if (row.quoted_price, row.quoted_currency) != (offer.unit_price, offer.currency):
        raise procurement_error(
            "Цена предложения изменилась. Откройте черновик и проверьте новую цену.",
            code="quote_changed",
        )


@transaction.atomic
def cancel_request(request, reason: str):
    request = locked_requests([request.pk])[0]
    if request.status == PurchaseRequestStatus.CANCELLED:
        raise procurement_error("Заявка уже отменена.")
    rows = list(with_receipt_totals(request.items.all()))
    if all(row.received == row.quantity for row in rows):
        raise procurement_error("Поставка уже получена полностью.")
    if any(row.drafted for row in rows):
        raise procurement_error(
            "Оформите или удалите черновики фактического прихода перед отменой."
        )
    if not reason.strip():
        raise procurement_error("Укажите причину отмены.", status=400)
    request.status = PurchaseRequestStatus.CANCELLED
    request.cancellation_reason = reason.strip()
    request.cancelled_at = timezone.now()
    request.save(update_fields=["status", "cancellation_reason", "cancelled_at", "updated_at"])
    return request


@transaction.atomic
def create_receipt(*, request, rows, user, document_number="", comment="", date=None):
    from apps.trade.services.purchases import PurchaseItemInput, create_draft

    request = locked_requests([request.pk])[0]
    if request.status != PurchaseRequestStatus.CONFIRMED:
        raise procurement_error("Приход оформляется по подтверждённой заявке.")
    available = {
        item.pk: item
        for item in with_receipt_totals(
            request.items.select_related("part", "requirement__order"),
        )
    }
    used = set()
    items = []
    for row in rows:
        item = available.get(row["item"])
        qty = positive_quantity(row["quantity"])
        if item is None or item.pk in used:
            raise procurement_error("Укажите разные позиции этой заявки.")
        if qty > item.quantity - item.received - item.drafted:
            raise procurement_error("Количество превышает остаток неполученных позиций заявки.")
        cost = row.get("unit_cost")
        if cost is None and item.quoted_currency == OfferCurrency.RUB:
            cost = item.quoted_price
        if cost is None:
            raise procurement_error("Укажите фактическую себестоимость в рублях.", status=400)
        used.add(item.pk)
        items.append(
            PurchaseItemInput(
                part=item.part,
                condition=row.get("condition", "new"),
                quantity=qty,
                unit_cost=cost,
                sale_price=row.get("sale_price"),
                reserved_for_order=item.requirement.order if item.requirement else None,
                request_item=item,
            )
        )
    return create_draft(
        supplier=request.supplier,
        items=items,
        date_value=date,
        user=user,
        document_number=document_number,
        comment=comment or f"Приход по заявке №{request.pk}",
    )
