from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import IntegrityError, connection, connections, transaction
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.trade.services import sales
from apps.warehouse import selectors
from apps.warehouse.models import LotSource, MovementKind, StockMovement, StorageLocationKind
from apps.warehouse.services import inventory, stock
from apps.warehouse.services.storage_locations import create_location, system_location
from tests.factories import (
    ClientFactory,
    PartFactory,
    StockLotFactory,
    WarehouseFactory,
    make_receptionist,
    make_storekeeper,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def _cell(warehouse, code):
    return create_location(
        warehouse=warehouse,
        code=code,
        name=f"Ячейка {code}",
        kind="cell",
        parent=None,
    )


@pytest.fixture
def api():
    client = APIClient()
    client.force_authenticate(make_storekeeper())
    return client


def _receive(lot, warehouse, location, quantity, owner=None):
    return stock.receive(
        lot=lot,
        warehouse=warehouse,
        location=location,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:location-test",
        user=None,
        owner=owner,
    )


def test_addressed_transfer_and_history_keep_warehouse_totals(api):
    warehouse = service_main_warehouse()
    source = _cell(warehouse, "A-1")
    target = _cell(warehouse, "B-1")
    lot = StockLotFactory(unit_cost="4.25")
    owner = ClientFactory()
    _receive(lot, warehouse, source, "5", owner)
    request = {
        "lot": lot.pk,
        "quantity": "2",
        "from_warehouse": warehouse.pk,
        "to_warehouse": warehouse.pk,
        "from_location": source.pk,
        "to_location": target.pk,
        "owner": owner.pk,
    }
    response = api.post(
        BASE + "/stock/transfers/", request, format="json", HTTP_IDEMPOTENCY_KEY="move-one"
    )
    assert response.status_code == 201, response.data
    again = api.post(
        BASE + "/stock/transfers/", request, format="json", HTTP_IDEMPOTENCY_KEY="move-one"
    )
    assert again.data == response.data
    moves = response.data["movements"]
    assert [(row["location"], row["quantity"], row["owner"]) for row in moves] == [
        (source.pk, "-2.000", owner.pk),
        (target.pk, "2.000", owner.pk),
    ]
    assert {row["document_ref"] for row in moves} == {response.data["document_ref"]}
    assert selectors.lot_balance(lot, warehouse=warehouse, owner=owner) == Decimal("5")
    assert selectors.stock_value(warehouse=warehouse) == 0
    result = api.get(f"{BASE}/lots/{lot.pk}/locations/")
    assert [(row["location_code"], row["quantity"]) for row in result.data] == [
        ("A-1", "3.000"),
        ("B-1", "2.000"),
    ]
    filtered = api.get(BASE + "/stock/", {"location": target.pk, "owner": owner.pk})
    assert filtered.data["results"][0]["quantity"] == "2.000"
    assert filtered.data["results"][0]["available_quantity"] == "2.000"
    assert StockMovement.objects.filter(lot=lot).count() == 3


def test_wrong_warehouse_same_cell_and_atomic_batch_errors(api):
    warehouse = service_main_warehouse()
    first = _cell(warehouse, "A-2")
    second = _cell(warehouse, "B-2")
    foreign = _cell(WarehouseFactory(), "EXTERNAL-2")
    lot, other = StockLotFactory.create_batch(2)
    _receive(lot, warehouse, first, "3")
    _receive(other, warehouse, first, "1")
    payload = {
        "from_warehouse": warehouse.pk,
        "to_warehouse": warehouse.pk,
        "from_location": first.pk,
        "to_location": second.pk,
        "allocations": [
            {"lot": lot.pk, "quantity": "1"},
            {"lot": other.pk, "quantity": "2"},
        ],
    }
    for dest in (first.pk, foreign.pk, second.pk):
        response = api.post(
            BASE + "/stock/transfers/", {**payload, "to_location": dest}, format="json"
        )
        assert response.status_code == 400, response.data
        assert StockMovement.objects.count() == 2
    assert selectors.lot_balance(lot, location=first) == Decimal("3")
    assert selectors.lot_balance(lot, location=second) == 0


def test_quarantine_blocks_sale_fifo_and_ordinary_release(api):
    warehouse = service_main_warehouse()
    quarantine = system_location(warehouse, StorageLocationKind.QUARANTINE)
    available = _cell(warehouse, "SALES-A")
    lot = stock.create_lot(
        part=PartFactory(sale_price="15.00"),
        condition="used",
        unit_cost="3",
        source=LotSource.TEARDOWN,
    )
    receipt = stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="2",
        kind=MovementKind.TEARDOWN_IN,
        document_ref="teardown:address",
        user=None,
    )
    assert receipt.location == quarantine
    assert selectors.lot_balance(lot, warehouse=warehouse) == 2
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 0
    with pytest.raises(stock.InsufficientStock):
        stock.pick_lots_fifo(part=lot.part, warehouse=warehouse, quantity="1")
    with pytest.raises(stock.InsufficientStock):
        stock.issue(
            lot=lot,
            warehouse=warehouse,
            quantity="1",
            kind=MovementKind.ORDER_OUT,
            user=None,
            document_ref="orderpart:blocked",
        )

    user = make_storekeeper()
    draft = sales.create_draft(user=user)
    with pytest.raises(BusinessRuleViolation, match="подтверждённым допуском"):
        sales.add_item(sale=draft, lot=lot, quantity="1")
    payload = {
        "lot": lot.pk,
        "from_location": quarantine.pk,
        "to_location": available.pk,
        "quantity": "1",
        "comment": "Проверка на стенде завершена",
    }
    response = api.post(
        BASE + "/stock/transfers/",
        {**payload, "from_warehouse": warehouse.pk, "to_warehouse": warehouse.pk},
        format="json",
    )
    assert response.status_code == 400
    api.force_authenticate(make_receptionist())
    assert api.post(BASE + "/stock/quarantine-releases/", payload, format="json").status_code == 403
    api.force_authenticate(user)
    response = api.post(BASE + "/stock/quarantine-releases/", payload, format="json")
    assert response.status_code == 201, response.data
    assert selectors.lot_balance(lot, location=quarantine) == 1
    assert selectors.lot_balance(lot, location=available) == 1
    assert stock.pick_lots_fifo(part=lot.part, warehouse=warehouse, quantity="1")[0].lot == lot
    sales.add_item(sale=draft, lot=lot, quantity="1")
    sales.post(sale=draft, user=user)
    sales.void(sale=draft, user=user)
    assert selectors.lot_balance(lot, location=available) == 1
    assert selectors.lot_balance(lot, location=quarantine) == 1


def test_inventory_keeps_addresses_and_rejects_stale_count(api):
    warehouse = service_main_warehouse()
    first, second = _cell(warehouse, "INV-A"), _cell(warehouse, "INV-B")
    lot = StockLotFactory()
    _receive(lot, warehouse, first, "3")
    _receive(lot, warehouse, second, "4")
    doc = inventory.create_draft(warehouse=warehouse, user=make_storekeeper())
    endpoint = f"{BASE}/inventories/{doc.pk}/"
    rows = [
        {"lot": lot.pk, "location": first.pk, "actual_quantity": "2"},
        {"lot": lot.pk, "location": second.pk, "actual_quantity": "4"},
    ]
    result = api.put(endpoint + "lines/", rows, format="json")
    assert result.status_code == 200, result.data
    assert len(result.data) == 2
    _receive(lot, warehouse, second, "1")
    assert api.put(endpoint + "lines/", rows, format="json").status_code == 200
    assert api.post(endpoint + "apply/", {}, format="json").status_code == 409
    assert not StockMovement.objects.filter(kind=MovementKind.INVENTORY_ADJUST).exists()
    recount = [dict(rows[1], actual_quantity="5", recount=True)]
    assert api.put(endpoint + "lines/", recount, format="json").status_code == 200
    response = api.post(endpoint + "apply/", {}, format="json")
    assert response.status_code == 200, response.data
    assert selectors.lot_balance(lot, location=first) == 2
    assert selectors.lot_balance(lot, location=second) == 5


def test_hierarchy_permissions_scan_and_label_preview(api):
    warehouse = service_main_warehouse()
    endpoint = BASE + "/storage-locations/"
    cabinet = api.post(
        endpoint,
        {
            "warehouse": warehouse.pk,
            "kind": "cabinet",
            "code": "CAB-1",
            "name": "Шкаф",
        },
        format="json",
    )
    assert cabinet.status_code == 201, cabinet.data
    shelf = api.post(
        endpoint,
        {
            "warehouse": warehouse.pk,
            "kind": "shelf",
            "code": "SHELF-1",
            "name": "Полка",
            "parent": cabinet.data["id"],
        },
        format="json",
    )
    assert shelf.status_code == 201, shelf.data
    invalid = api.post(
        endpoint,
        {
            "warehouse": WarehouseFactory().pk,
            "kind": "cell",
            "code": "CELL-X",
            "name": "Ячейка",
            "parent": shelf.data["id"],
        },
        format="json",
    )
    assert invalid.status_code == 400
    cell = _cell(warehouse, "LABEL-1")
    assert cell.barcode.startswith("5") and len(cell.barcode) == 12
    response = api.get(BASE + f"/scan/{cell.barcode}/")
    assert response.data["url"] == f"/stock/locations/{cell.pk}"
    assert response.data["type"] == "location"
    png = api.get(BASE + "/labels/preview/", {"template": "location", "object_id": cell.pk})
    assert png.status_code == 200
    assert png.content.startswith(b"\x89PNG\r\n\x1a\n")
    api.force_authenticate(make_receptionist())
    assert api.get(endpoint).status_code == 200
    assert api.post(endpoint, {"warehouse": warehouse.pk}, format="json").status_code == 403
    assert APIClient().get(BASE + f"/scan/{cell.barcode}/").status_code == 401


def test_postgres_rejects_mismatched_warehouse_at_database_level():
    if connection.vendor != "postgresql":
        pytest.skip("Составной внешний ключ проверяется на PostgreSQL.")
    warehouse = service_main_warehouse()
    lot = StockLotFactory()
    movement = _receive(lot, warehouse, _cell(warehouse, "DB-1"), "1")
    wrong = _cell(WarehouseFactory(), "DB-2")
    with pytest.raises(IntegrityError), transaction.atomic():
        StockMovement.objects.filter(pk=movement.pk).update(location=wrong)
    movement.refresh_from_db()
    assert movement.location.warehouse_id == warehouse.pk


@pytest.mark.django_db(transaction=True)
def test_parallel_moves_cannot_spend_the_same_cell_balance():
    if connection.vendor != "postgresql":
        pytest.skip("Конкурентные блокировки строк проверяются на PostgreSQL.")
    warehouse = service_main_warehouse()
    source = _cell(warehouse, "LOCK-SOURCE")
    destinations = [_cell(warehouse, f"LOCK-{number}") for number in (1, 2)]
    lot = StockLotFactory()
    _receive(lot, warehouse, source, "1")
    start = Barrier(2)

    def run(target):
        try:
            start.wait(timeout=10)
            stock.move(
                lot=lot,
                from_warehouse=warehouse,
                to_warehouse=warehouse,
                from_location=source,
                to_location=target,
                quantity="1",
                owner=None,
                document_ref=f"transfer:{target.pk}",
                user=None,
            )
            return True
        except stock.InsufficientStock:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(run, destinations))
    assert sum(results) == 1
    assert selectors.lot_balance(lot, location=source) == 0
    assert selectors.lot_balance(lot, warehouse=warehouse) == 1
    assert StockMovement.objects.filter(lot=lot).count() == 3


def test_batch_write_off_is_atomic_and_requires_stock_permissions(api):
    warehouse = service_main_warehouse()
    location = _cell(warehouse, "WRITEOFF-A")
    first, second = StockLotFactory.create_batch(2)
    _receive(first, warehouse, location, "2")
    _receive(second, warehouse, location, "1")
    endpoint = BASE + "/stock/write-offs/batch/"
    payload = {
        "warehouse": warehouse.pk,
        "location": location.pk,
        "reason": "Дефект",
        "allocations": [{"lot": first.pk, "quantity": "1"}, {"lot": second.pk, "quantity": "2"}],
    }
    response = api.post(endpoint, payload, format="json")
    assert response.status_code == 400
    assert StockMovement.objects.count() == 2
    payload["allocations"][1]["quantity"] = "1"
    api.force_authenticate(make_receptionist())
    assert api.post(endpoint, payload, format="json").status_code == 403
    api.force_authenticate(make_storekeeper())
    response = api.post(endpoint, payload, format="json")
    assert response.status_code == 201, response.data
    assert selectors.lot_balance(first, location=location) == 1
    assert selectors.lot_balance(second, location=location) == 0


@pytest.mark.django_db
def test_quarantine_opening_and_defect_reason(api):
    warehouse = service_main_warehouse()
    quarantine = system_location(warehouse, StorageLocationKind.QUARANTINE)
    payload = {
        "warehouse": warehouse.pk,
        "location": quarantine.pk,
        "part": PartFactory().pk,
        "quantity": "2.5",
    }
    url = BASE + "/stock/openings/"
    rejected = api.post(url, payload, format="json")
    assert rejected.data["code"] == "invalid_storage_location"
    assert not StockMovement.objects.filter(location=quarantine).exists()
    payload["comment"] = "Нужна проверка"
    created = api.post(url, payload, format="json")
    assert created.status_code == 201
    write = {
        "warehouse": warehouse.pk,
        "location": quarantine.pk,
        "allocations": [{"lot": created.data["lot_id"], "quantity": "0.5"}],
        "reason": "Брак: пробой",
    }
    for _ in range(2):
        response = api.post(
            BASE + "/stock/write-offs/batch/", write, format="json", HTTP_IDEMPOTENCY_KEY="scrap"
        )
        assert response.status_code == 201
    issue = StockMovement.objects.get(location=quarantine, kind=MovementKind.WRITE_OFF)
    assert issue.comment == write["reason"]
    assert selectors.lot_balance(issue.lot, location=quarantine) == Decimal("2")
    assert selectors.lot_balance(issue.lot, available_only=True) == 0


def test_write_off_requires_explicit_quarantine_address(api):
    warehouse = service_main_warehouse()
    quarantine = system_location(warehouse, StorageLocationKind.QUARANTINE)
    lot = StockLotFactory()
    _receive(lot, warehouse, quarantine, "2")
    row = {"lot": lot.pk, "quantity": "1"}
    payload = {"warehouse": warehouse.pk, "reason": "Расход"}
    for path, entries in [("write-offs", row), ("write-offs/batch", {"allocations": [row]})]:
        response = api.post(f"{BASE}/stock/{path}/", payload | entries, format="json")
        assert response.status_code == 400, response.data
    assert selectors.lot_balance(lot, location=quarantine) == 2


def test_inventory_revision_checks_stale_edits_posting_and_retries(api):
    from urllib.parse import urlencode

    warehouse = service_main_warehouse()
    address = _cell(warehouse, "REV-1")
    lot = StockLotFactory()
    _receive(lot, warehouse, address, "5")
    response = api.post(BASE + "/inventories/", {"warehouse": warehouse.pk}, format="json")
    doc = response.data
    base = f"{BASE}/inventories/{doc['id']}/"
    old = "?" + urlencode({"revision": doc["updated_at"]})
    data = [{"lot": lot.pk, "location": address.pk, "actual_quantity": "4"}]
    for _ in range(2):
        saved = api.put(base + "lines/" + old, data, format="json", HTTP_IDEMPOTENCY_KEY="count-1")
        assert saved.status_code == 200, saved.data
    rev = saved.data[0]["revision"]
    assert rev != doc["updated_at"]
    assert rev == api.get(base).data["updated_at"]
    data[0]["actual_quantity"] = "2"
    assert api.put(base + "lines/" + old, data, format="json").status_code == 409
    assert api.post(base + "apply/" + old, {}, format="json").status_code == 409
    assert selectors.lot_balance(lot, location=address) == 5
    current = "?" + urlencode({"revision": rev})
    assert api.post(base + "apply/" + current, {}, format="json").status_code == 200
    assert selectors.lot_balance(lot, location=address) == 4


def test_change_owner_does_not_take_quarantine_stock():
    warehouse = service_main_warehouse()
    lot = stock.create_lot(
        part=PartFactory(),
        condition="used",
        unit_cost="3",
        source=LotSource.TEARDOWN,
    )
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="2",
        kind=MovementKind.TEARDOWN_IN,
        document_ref="teardown:owner",
        user=None,
    )
    with pytest.raises(stock.InsufficientStock):
        stock.change_owner(
            lot=lot,
            warehouse=warehouse,
            quantity="2",
            owner=None,
            new_owner=ClientFactory(),
            document_ref="owner:quarantine",
            user=make_storekeeper(),
        )
    quarantine = system_location(warehouse, StorageLocationKind.QUARANTINE)
    assert selectors.lot_balance(lot, location=quarantine, owner=None) == 2
