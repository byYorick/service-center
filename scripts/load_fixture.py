"""Данные нагрузки для одноразовой базы sc_load_*."""

import json
import sys
from pathlib import Path

from django.db import connection, transaction
from django.utils import timezone
from tests.factories import ClientFactory, WorkTypeFactory, make_admin, service_main_warehouse

from apps.clients.models import Device
from apps.orders.models import OrderStatus, RepairOrder
from apps.warehouse.models import (
    LotCondition,
    LotSource,
    MovementKind,
    Part,
    StockLot,
    StockMovement,
)
from apps.warehouse.services import stock
from apps.warehouse.services.storage_locations import system_location

if connection.vendor != "postgresql" or not Path(connection.settings_dict["NAME"]).name.startswith(
    "sc_load_"
):
    raise SystemExit("Нужна одноразовая база PostgreSQL с префиксом sc_load_.")
if Part.objects.exists() or RepairOrder.objects.exists() or StockMovement.objects.exists():
    raise SystemExit("Стенд нагрузки требует пустых справочника, заказов и движений.")

PARTS = 5000
ORDERS = 10000
MOVES_PER_PART = 20
PASSWORD = "load-ci-only-password"
users = [make_admin(username=f"load_operator_{index}", password=PASSWORD) for index in range(5)]
client = ClientFactory(name="Клиент синтетической проверки")
work = WorkTypeFactory()
warehouse = service_main_warehouse()
location = system_location(warehouse)
parts = Part.objects.bulk_create(
    (
        Part(article=f"LOAD-{index:05d}", sku=f"LOAD-{index:05d}", name=f"Компонент {index}")
        for index in range(PARTS)
    ),
    batch_size=500,
)
devices = Device.objects.bulk_create(
    (
        Device(client=client, kind="ИБП", model="LOAD", serial_number=f"LOAD-{index:05d}")
        for index in range(ORDERS)
    ),
    batch_size=500,
)
now = timezone.now()
orders = RepairOrder.objects.bulk_create(
    (
        RepairOrder(
            number=f"2099-{index + 1:05d}",
            barcode=f"1{index + 1:011d}",
            client=client,
            device=device,
            receptionist=users[index % len(users)],
            accepted_at=now,
            status=OrderStatus.IN_REPAIR,
        )
        for index, device in enumerate(devices)
    ),
    batch_size=500,
)
lots = StockLot.objects.bulk_create(
    (
        StockLot(
            part=part,
            barcode=f"2{index + 1:011d}",
            unit_cost="1.00",
            condition=LotCondition.NEW,
            source=LotSource.OPENING,
            received_at=now,
        )
        for index, part in enumerate(parts)
    ),
    batch_size=500,
)

for index in range(0, len(lots), 100):
    with transaction.atomic():
        for lot in lots[index : index + 100]:
            for _ in range(MOVES_PER_PART):
                stock.receive(
                    lot=lot,
                    warehouse=warehouse,
                    location=location,
                    kind=MovementKind.OPENING_IN,
                    quantity="1",
                    user=users[0],
                    document_ref="opening:load-fixture",
                )

counts = {
    "parts": Part.objects.count(),
    "orders": RepairOrder.objects.count(),
    "movements": StockMovement.objects.count(),
}
assert counts == {"parts": PARTS, "orders": ORDERS, "movements": PARTS * MOVES_PER_PART}
json.dump(
    {
        "counts": counts,
        "users": [user.username for user in users],
        "work": work.pk,
        "lots": [lot.pk for lot in lots[: len(users)]],
        "orders": [row.pk for row in orders[: len(users)]],
        "password": PASSWORD,
    },
    sys.stdout,
)
