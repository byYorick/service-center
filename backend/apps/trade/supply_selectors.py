from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from apps.orders.models import OrderStatus, OrderUrgency, RepairPartRequirement
from apps.orders.services.requirements import ACTIVE_STATUSES
from apps.warehouse.models import Part, StockReservation
from apps.warehouse.selectors import replenishment_warehouse, stock_by_part

from .models import PurchaseRequestItem, PurchaseRequestStatus, PurchaseStatus, SupplierOffer
from .services.offers import is_fresh, round_quantity

ZERO = Decimal("0")
CONFIRMED_DEMAND_STATUSES = (OrderStatus.AWAITING_PARTS, OrderStatus.IN_REPAIR)


def with_receipt_totals(items):
    return items.annotate(
        received=Sum(
            "receipt_items__quantity",
            filter=Q(receipt_items__purchase__status=PurchaseStatus.POSTED),
            default=ZERO,
        ),
        drafted=Sum(
            "receipt_items__quantity",
            filter=Q(receipt_items__purchase__status=PurchaseStatus.DRAFT),
            default=ZERO,
        ),
    )


def current_deliveries():
    return with_receipt_totals(
        PurchaseRequestItem.objects.filter(
            request__status=PurchaseRequestStatus.CONFIRMED,
            request__expected_on__gte=timezone.localdate(),
        )
    )


def need_balances(requirements):
    """Покрытие потребностей по складским резервам, с сохранением частичного расхода."""
    balances = defaultdict(lambda: ZERO)
    refs = {f"repairpartrequirement:{item.pk}": item.pk for item in requirements}
    if not refs:
        return balances
    rows = StockReservation.objects.filter(document_ref__in=refs).values(
        "document_ref",
        "reserved",
        "issued",
        "used",
    )
    for row in rows:
        balances[refs[row["document_ref"]]] += row["reserved"] + row["issued"] + row["used"]
    return balances


def remaining_needs(rows: list[RepairPartRequirement]) -> list[RepairPartRequirement]:
    coverage = need_balances(rows)
    for line in current_deliveries().filter(requirement_id__in=[row.pk for row in rows]):
        coverage[line.requirement_id] += max(ZERO, line.coverage - line.received)
    for row in rows:
        row.remaining = row.quantity - coverage[row.pk]
    return [row for row in rows if row.remaining > 0]


def deficit_rows(parts: list[Part]) -> list[dict]:
    selected = {part.pk for part in parts}
    warehouse = replenishment_warehouse()
    stock = (
        {
            row.part.pk: row
            for row in stock_by_part(warehouse=warehouse, owner=None, part_ids=list(selected))
        }
        if warehouse
        else {}
    )
    needs = list(
        RepairPartRequirement.objects.filter(
            part_id__in=selected,
            cancelled_at__isnull=True,
            order__status__in=ACTIVE_STATUSES,
        ).select_related("order")
    )
    coverage = need_balances(needs)
    deadlines = defaultdict(list)
    arrivals = defaultdict(list)
    today = timezone.localdate()
    priced = set(
        SupplierOffer.objects.filter(
            part_id__in=selected, supplier__is_active=True, valid_until__gte=today
        ).values_list("part_id", flat=True)
    )
    demand = defaultdict(lambda: ZERO)
    urgent = defaultdict(lambda: ZERO)
    outstanding = {}
    normal_needs = set()
    other_needs = set()
    for need in needs:
        amount = max(ZERO, need.quantity - coverage[need.pk])
        outstanding[need.pk] = amount
        if need.order.status not in CONFIRMED_DEMAND_STATUSES:
            other_needs.add(need.pk)
            continue
        when = timezone.localdate(need.order.promised_at) if need.order.promised_at else None
        deadlines[need.part_id].append(
            dict(
                order=need.order_id,
                number=need.order.number,
                due=when,
                amount=amount,
                covered=coverage[need.pk],
                need=need.pk,
            )
        )
        demand[need.part_id] += amount
        if need.order.urgency == OrderUrgency.URGENT:
            urgent[need.part_id] += amount
        else:
            normal_needs.add(need.pk)
    expected = defaultdict(lambda: ZERO)
    committed_to_normal = defaultdict(lambda: ZERO)
    committed_outside_report = defaultdict(lambda: ZERO)
    deliveries = (
        with_receipt_totals(
            PurchaseRequestItem.objects.filter(
                part_id__in=selected, request__status=PurchaseRequestStatus.CONFIRMED
            )
        )
        .select_related("request", "request__supplier")
        .order_by("request__expected_on", "id")
    )
    for item in deliveries:
        left = max(ZERO, item.quantity - item.received)
        if not left:
            continue
        eta = item.request.expected_on
        late = eta is not None and eta < today
        entry = dict(
            request=item.request_id,
            supplier=item.request.supplier.name,
            eta=eta,
            amount=left,
            late=late,
            committed=ZERO,
            need=item.requirement_id,
        )
        arrivals[item.part_id].append(entry)
        if not eta or late:
            continue
        if item.requirement_id in outstanding:
            entry["committed"] = min(
                outstanding[item.requirement_id], max(ZERO, item.coverage - item.received)
            )
        expected[item.part_id] += max(ZERO, item.quantity - item.received)
        need_id = item.requirement_id
        if need_id in normal_needs or need_id in other_needs:
            committed = min(outstanding[need_id], max(ZERO, item.coverage - item.received))
            outstanding[need_id] -= committed
            if need_id in other_needs:
                committed_outside_report[item.part_id] += committed
            else:
                committed_to_normal[item.part_id] += committed
    return [
        _forecast(
            _deficit(
                part=part,
                stock=stock.get(part.pk),
                demand=demand[part.pk],
                urgent=urgent[part.pk],
                expected=expected[part.pk],
                expected_for_repair=expected[part.pk] - committed_outside_report[part.pk],
                committed_to_normal=committed_to_normal[part.pk],
            ),
            deadlines[part.pk],
            arrivals[part.pk],
            today,
            part.pk in priced,
        )
        for part in parts
    ]


def _forecast(row, needs, arrivals, today, priced):
    # Не расходуем поставки, закреплённые за более поздними заказами.
    dates = sorted({max(n["due"], today) for n in needs if n["due"] and n["amount"]})
    peak = ZERO
    first = None
    for date in dates:
        due = {n["need"]: n["amount"] for n in needs if n["due"] and n["due"] <= date}
        supply = sum(
            (
                a["amount"] - (ZERO if a["need"] in due else a["committed"])
                for a in arrivals
                if not a["late"] and a["eta"] and a["eta"] <= date
            ),
            ZERO,
        )
        gap = max(ZERO, sum(due.values(), ZERO) - row["available"] - supply)
        if gap and not first:
            first = date
        peak = max(peak, gap)
    row.update(
        deadline=first, deadline_shortage=peak, needs=needs, arrivals=arrivals, priced=priced
    )
    return row


def _deficit(*, part, stock, demand, urgent, expected, expected_for_repair, committed_to_normal):
    target = part.target_stock if part.target_stock is not None else part.min_stock
    free = stock.available_quantity if stock else ZERO
    held = stock.reserved_quantity if stock else ZERO
    suggested = max(ZERO, target + demand - free - expected_for_repair)
    return {
        "part": part.pk,
        "article": part.article,
        "unit": part.unit,
        "name": part.name,
        "target": target,
        "physical": stock.quantity if stock else ZERO,
        "issued": stock.issued_quantity if stock else ZERO,
        "quarantine": stock.quarantine_quantity if stock else ZERO,
        "minimum_shortage": stock.available_shortage if stock else part.min_stock,
        "available": free,
        "reserved": held,
        "demand": demand,
        "expected": expected,
        "urgent_shortage": max(ZERO, urgent - free - (expected_for_repair - committed_to_normal)),
        "repair_shortage": max(ZERO, demand - free - expected_for_repair),
        "suggested": suggested,
    }


def compare_offers(*, part_id: int, quantity: Decimal) -> list[dict]:
    offers = SupplierOffer.objects.filter(part_id=part_id, supplier__is_active=True).select_related(
        "supplier",
        "part",
    )
    results = []
    for offer in offers:
        amount = round_quantity(quantity, offer)
        goods = (amount * offer.unit_price).quantize(Decimal("0.01"), ROUND_HALF_UP)
        fresh = is_fresh(offer)
        availability = "unknown"
        if fresh and offer.available_quantity is not None:
            availability = "enough" if offer.available_quantity >= amount else "shortfall"
        results.append(
            {
                "offer": offer,
                "quantity": amount,
                "goods_total": goods,
                "total": goods + offer.delivery_cost if offer.delivery_cost is not None else None,
                "availability": availability,
                "fresh": fresh,
            }
        )
    return sorted(
        results,
        key=lambda row: (
            not row["fresh"],
            row["offer"].currency,
            row["total"] is None,
            row["total"] if row["total"] is not None else row["goods_total"],
            row["offer"].pk,
        ),
    )


def repair_supply(rows):
    """Свободный собственный запас и только привязанные к ремонту заявки."""
    if not rows:
        return
    warehouse = replenishment_warehouse()
    stock = (
        {
            item.part.pk: item.available_quantity
            for item in stock_by_part(
                warehouse=warehouse, owner=None, part_ids=list({row.part_id for row in rows})
            )
        }
        if warehouse
        else {}
    )
    lines = with_receipt_totals(
        PurchaseRequestItem.objects.filter(
            requirement_id__in=[row.pk for row in rows],
            request__status__in=[PurchaseRequestStatus.DRAFT, PurchaseRequestStatus.CONFIRMED],
        ).select_related("request")
    ).order_by("pk")
    by_need = defaultdict(list)
    for line in lines:
        if line.quantity > line.received:
            by_need[line.requirement_id].append(line)
    today = timezone.localdate()
    for row in rows:
        row.free_stock = max(ZERO, stock.get(row.part_id, ZERO))
        row.expected = ZERO
        row.requests = []
        for line in by_need[row.pk]:
            draft = line.request.status == PurchaseRequestStatus.DRAFT
            late = not draft and line.request.expected_on < today
            if not draft and not late:
                row.expected += max(ZERO, line.coverage - line.received)
            row.requests.append(
                dict(
                    id=line.request_id,
                    status="Черновик" if draft else "Задержана" if late else "Подтверждена",
                    draft=draft,
                )
            )
        row.shortage = max(ZERO, row.outstanding - row.free_stock - row.expected)
