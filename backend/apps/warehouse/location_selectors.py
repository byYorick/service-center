from __future__ import annotations

from decimal import Decimal

from django.db.models import QuerySet, Sum

from apps.warehouse.models import StockLot, StockMovement, StorageLocation
from apps.warehouse.reservation_selectors import UNAVAILABLE_KINDS, active_reservations


def location_contents(location: StorageLocation) -> QuerySet:
    return (
        StockMovement.objects.filter(location=location)
        .values(
            "lot_id",
            "lot__barcode",
            "lot__part__article",
            "lot__part__name",
            "owner_id",
            "owner__name",
        )
        .annotate(quantity=Sum("quantity"))
        .filter(quantity__gt=0)
        .order_by("lot__part__article", "lot_id", "owner_id")
    )


def lot_locations(lot: StockLot) -> QuerySet:
    return (
        StockMovement.objects.filter(lot=lot)
        .values(
            "location_id",
            "location__code",
            "location__kind",
            "warehouse_id",
            "warehouse__name",
            "owner_id",
            "owner__name",
        )
        .annotate(quantity=Sum("quantity"))
        .filter(quantity__gt=0)
        .order_by("warehouse__name", "location__code", "owner_id")
    )


def lot_location_availability(lot: StockLot) -> list[dict]:
    reserved = {
        (row["location_id"], row["owner_id"]): row["quantity"]
        for row in active_reservations(all_owners=True)
        .filter(lot=lot)
        .values("location_id", "owner_id")
        .annotate(quantity=Sum("reserved"))
    }
    zero = Decimal("0")
    result = []
    for row in lot_locations(lot):
        held = reserved.get((row["location_id"], row["owner_id"]), zero)
        available = zero if row["location__kind"] in UNAVAILABLE_KINDS else row["quantity"] - held
        result.append({**row, "available_quantity": available})
    return result
