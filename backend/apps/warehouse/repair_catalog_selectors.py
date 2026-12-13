from decimal import Decimal

from apps.clients.models import Warehouse, WarehouseKind
from apps.warehouse.selectors import stock_by_part


def kit_availability(kit):
    items = list(kit.items.select_related("part"))
    warehouse = Warehouse.objects.filter(kind=WarehouseKind.SERVICE_MAIN, is_active=True).first()
    available = {}
    if warehouse is not None:
        available = {
            row.part.pk: row.available_quantity
            for row in stock_by_part(
                warehouse=warehouse, owner=None, part_ids=[item.part_id for item in items]
            )
        }
    return [
        {
            "part": item.part_id,
            "part_article": item.part.article,
            "required": item.quantity,
            "available": available.get(item.part_id, Decimal("0"))
            if item.part.is_active
            else Decimal("0"),
        }
        for item in items
    ]
