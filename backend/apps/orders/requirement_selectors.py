from collections import defaultdict
from decimal import Decimal


def with_reservations(rows):
    from apps.orders.services import requirements
    from apps.trade.supply_selectors import repair_supply
    from apps.warehouse.models import StockReservation

    rows = list(rows)
    ids = [requirements.requirement_ref(item) for item in rows]
    matches = defaultdict(list)
    reservations = StockReservation.objects.filter(document_ref__in=ids).select_related(
        "lot",
        "location__warehouse",
        "repair_location",
    )
    for reservation in reservations:
        matches[reservation.document_ref].append(reservation)
    for item in rows:
        stock_reservations = matches[requirements.requirement_ref(item)]
        item.stock_reservations = stock_reservations
        item.outstanding = (
            item.quantity
            - sum(
                (row.reserved + row.issued + row.used for row in stock_reservations), Decimal("0")
            )
            if item.cancelled_at is None
            else Decimal("0")
        )
    repair_supply(rows)
    return rows
