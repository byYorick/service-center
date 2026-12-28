"""Готовит синтетические данные браузерной проверки на отдельной базе."""

import json
import sys
from pathlib import Path

from django.db import connection
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    WorkTypeFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
    service_main_warehouse,
)

from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import stock

database = Path(connection.settings_dict["NAME"]).name
if not database.startswith("sc_browser_"):
    raise SystemExit("Браузерная проверка требует отдельную базу с префиксом sc_browser_.")

user = make_admin(username="browser_ci", password="browser-ci-test-password")
technician = make_technician(username="browser_tech", password="browser-ci-test-password")
make_receptionist(username="browser_reception", password="browser-ci-test-password")
make_storekeeper(username="browser_stock", password="browser-ci-test-password")
client = ClientFactory(name="Клиент проверки ремонта")
device = DeviceFactory(client=client, serial_number="SC-BROWSER-TEST")
work_type = WorkTypeFactory(price="100.00")
part = PartFactory(sale_price="50.00")
lot = stock.create_lot(
    part=part, condition=LotCondition.NEW, unit_cost="20.00", source=LotSource.PURCHASE
)
stock.receive(
    lot=lot,
    warehouse=service_main_warehouse(),
    quantity="2",
    kind=MovementKind.PURCHASE_IN,
    document_ref="purchase:browser-test",
    user=user,
)

json.dump(
    {
        "client": client.name,
        "client_id": client.pk,
        "device": device.serial_number,
        "device_id": device.pk,
        "work": work_type.pk,
        "lot": lot.pk,
        "part": part.pk,
        "technician_id": technician.pk,
    },
    sys.stdout,
    ensure_ascii=False,
)
