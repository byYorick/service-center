from __future__ import annotations

from decimal import Decimal

from django.db.models import DecimalField, OuterRef, QuerySet, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.warehouse.models import StockReservation, StorageLocationKind

ZERO = Decimal("0")
QUANTITY = DecimalField(max_digits=12, decimal_places=3)
UNAVAILABLE_KINDS = (StorageLocationKind.QUARANTINE, StorageLocationKind.REPAIR)


def active_reservations(
    *,
    warehouse=None,
    owner=None,
    location=None,
    all_owners: bool = False,
) -> QuerySet[StockReservation]:
    rows = StockReservation.objects.filter(reserved__gt=0).order_by()
    if warehouse is not None:
        rows = rows.filter(location__warehouse=warehouse)
    if location is not None:
        rows = rows.filter(location=location)
    if not all_owners:
        rows = rows.filter(owner=owner)
    return rows


def reservation_total(rows: QuerySet[StockReservation]) -> Decimal:
    return rows.aggregate(total=Sum("reserved", default=ZERO))["total"]


def reserved_per_lot(rows: QuerySet[StockReservation]):
    counts = (
        rows.filter(lot_id=OuterRef("pk"))
        .values("lot_id")
        .annotate(total=Sum("reserved"))
        .values("total")
    )
    return Coalesce(Subquery(counts, output_field=QUANTITY), Value(ZERO, output_field=QUANTITY))
