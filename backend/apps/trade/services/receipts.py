from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from apps.orders.models import RepairOrder
from apps.orders.services import requirements
from apps.trade.models import PurchaseRequestItem, PurchaseRequestStatus
from apps.trade.services.offers import procurement_error
from apps.trade.services.supply import lock_orders, locked_requests
from apps.trade.supply_selectors import need_balances, with_receipt_totals


def lock_receipt_requests(items):
    ids = {item.request_item.request_id for item in items if item.request_item_id}
    return {request.pk: request for request in locked_requests(ids)}


def prepare_post(purchase, items):
    requests = lock_receipt_requests(items)
    lock_orders(item.reserved_for_order_id for item in items if item.reserved_for_order_id)
    receipt_ids = {item.request_item_id for item in items if item.request_item_id}
    planned = {
        row.pk: row
        for row in with_receipt_totals(
            PurchaseRequestItem.objects.filter(pk__in=receipt_ids)
        ).select_related("requirement__order")
    }
    incoming = defaultdict(lambda: Decimal("0"))
    for item in items:
        if not item.request_item_id:
            continue
        row = planned[item.request_item_id]
        request = requests[row.request_id]
        incoming[row.pk] += item.quantity
        if (
            request.status != PurchaseRequestStatus.CONFIRMED
            or request.supplier_id != purchase.supplier_id
            or row.part_id != item.part_id
            or incoming[row.pk] > row.quantity - row.received
        ):
            raise procurement_error(
                "Приход превышает остаток или расходится с подтверждённой заявкой."
            )
    return planned


def reserve_received(*, item, warehouse, planned, user):
    if not item.reserved_for_order_id:
        return
    order = RepairOrder.objects.get(pk=item.reserved_for_order_id)
    if order.closed_at or order.status not in requirements.ACTIVE_STATUSES:
        return
    if item.request_item_id:
        row = planned[item.request_item_id]
        need = row.requirement
        if need is None or need.cancelled_at:
            return
        _reserve(
            need=need,
            item=item,
            warehouse=warehouse,
            user=user,
            cap=min(item.quantity, max(Decimal("0"), row.coverage - row.received)),
        )
        return
    needs = list(order.part_requirements.filter(part=item.part, cancelled_at__isnull=True))
    remaining = item.quantity
    for need in needs:
        if remaining <= 0:
            break
        remaining -= _reserve(need=need, item=item, warehouse=warehouse, user=user, cap=remaining)


def _reserve(*, need, item, warehouse, user, cap):
    covered = need_balances([need])[need.pk]
    qty = min(cap, max(Decimal("0"), need.quantity - covered))
    if qty > 0:
        requirements.reserve_for_requirement(
            requirement=need,
            lot=item.lot,
            warehouse=warehouse,
            quantity=qty,
            user=user,
        )
    return qty
