from __future__ import annotations

from decimal import Decimal

from django.db.models import QuerySet, Sum

from apps.warehouse.models import Part, StockLot, StockMovement, StorageLocation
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


def stock_at_locations(parts: list[Part]) -> dict[int, dict]:
    """Два групповых запроса на всю страницу. Количество клиента не входит в остаток."""
    stock = {
        p.pk: {"quantity": Decimal(0), "available": Decimal(0), "locations": []} for p in parts
    }
    if parts:
        held = {
            (r["lot__part_id"], r["location_id"]): r["quantity"]
            for r in active_reservations()
            .filter(lot__part_id__in=stock)
            .values("lot__part_id", "location_id")
            .annotate(quantity=Sum("reserved"))
        }
        placements = (
            StockMovement.objects.filter(owner=None, lot__part_id__in=stock)
            .values(
                "lot__part_id", "location_id", "location__code", "location__kind", "warehouse__name"
            )
            .annotate(quantity=Sum("quantity"))
            .filter(quantity__gt=0)
            .order_by("warehouse__name", "location__code")
        )
        for place in placements:
            part_id = place["lot__part_id"]
            row = stock[part_id]
            qty = place["quantity"]
            free = (
                Decimal(0)
                if place["location__kind"] in UNAVAILABLE_KINDS
                else max(Decimal(0), qty - held.get((part_id, place["location_id"]), 0))
            )
            row["quantity"] += qty
            row["available"] += free
            row["locations"].append(
                {
                    "id": place["location_id"],
                    "code": place["location__code"],
                    "kind": place["location__kind"],
                    "warehouse": place["warehouse__name"],
                    "quantity": qty,
                    "available": free,
                }
            )
    return stock
