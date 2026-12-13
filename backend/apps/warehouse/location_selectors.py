from __future__ import annotations

from django.db.models import QuerySet, Sum

from apps.warehouse.models import StockLot, StockMovement, StorageLocation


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
