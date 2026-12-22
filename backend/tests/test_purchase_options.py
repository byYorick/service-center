import pytest
from rest_framework.test import APIClient

from apps.warehouse.models import MovementKind, PartCategory, StorageLocation, StorageLocationKind
from apps.warehouse.services import reservations, stock
from apps.warehouse.services.catalog import create_part
from apps.warehouse.services.storage_locations import system_location
from tests.factories import (
    ClientFactory,
    StockLotFactory,
    make_receptionist,
    make_storekeeper,
    service_main_warehouse,
)
from tests.factories.catalogs import SupplierFactory

pytestmark = pytest.mark.django_db
BASE = "/api/v1/parts/"
OPTIONS = BASE + "purchase-options/"


def test_link_code_and_lookup():
    api = APIClient()
    api.force_authenticate(make_storekeeper())
    left = SupplierFactory()
    right = SupplierFactory()
    part = create_part(article="R1", name="Деталь")
    other = create_part(article="R2", name="Запчасть")

    def link(p, s, code):
        return api.post(
            f"{BASE}{p.pk}/vendor-codes/", {"supplier_id": s.pk, "vendor_sku": code}, format="json"
        )

    assert link(part, left, " AX-1 ").status_code == 200
    assert link(part, left, "AX-1").status_code == 200
    assert link(other, right, "AX-1").status_code == 200
    assert link(part, right, "AX-1").status_code == 400
    assert link(part, right, "AX-2").status_code == 200
    assert part.vendor_codes.count() == 2
    assert api.get(OPTIONS, {"q": "ax-1"}).data["count"] == 2
    results = api.get(OPTIONS, {"q": "AX-1", "supplier": right.pk}).data["results"]
    assert [r["part"]["id"] for r in results] == [other.pk]
    assert results[0]["stock"]["available"] == "0.000"
    assert link(part, left, " ").status_code == 400
    assert link(part, SupplierFactory(is_active=False), "X").status_code == 400
    api.force_authenticate(make_receptionist())
    assert link(part, left, "X").status_code == 403


def test_stock_at_addresses_and_marking():
    user = make_storekeeper()
    api = APIClient()
    api.force_authenticate(user)
    category = PartCategory.objects.get(name="SMD-резисторы")
    part = create_part(
        name="Резистор",
        category=category,
        card={
            "component": {
                "markings": ["103"],
                "package": "0805",
                "parameters": [{"code": "sc_r", "number": "10", "unit": "kΩ"}],
            }
        },
    )
    warehouse = service_main_warehouse()
    cell = StorageLocation.objects.create(
        warehouse=warehouse, code="A-11", name="Ячейка", kind="cell"
    )
    quarantine = system_location(warehouse, StorageLocationKind.QUARANTINE)
    for count, location, owner in [
        ("4", cell, None),
        ("2", cell, None),
        ("9", cell, ClientFactory()),
        ("3", quarantine, None),
    ]:
        lot = StockLotFactory(part=part)
        stock.receive(
            lot=lot,
            warehouse=warehouse,
            location=location,
            quantity=count,
            owner=owner,
            kind=MovementKind.PURCHASE_IN,
            document_ref="purchase:options",
            user=user,
        )
        if count == "4":
            reservations.reserve(
                lot=lot,
                warehouse=warehouse,
                location=cell,
                owner=None,
                quantity="1",
                document_ref="order:options",
                user=user,
            )
    filters = {
        "q": "103",
        "category": category.parent_id,
        "package": "0805",
        "parameter": "sc_r",
        "parameter_min": "10000",
        "parameter_max": "10000",
        "parameter_unit": "Ω",
    }
    result = api.get(OPTIONS, filters)
    assert result.status_code == 200, result.data
    row = result.data["results"][0]
    assert row["stock"]["quantity"] == "9.000"
    assert row["stock"]["available"] == "5.000"
    addresses = {item["code"]: item for item in row["stock"]["locations"]}
    assert addresses["A-11"]["available"] == "5.000"
    assert addresses[quarantine.code]["available"] == "0.000"
    assert row["markings"] == ["103"]
    assert api.get(OPTIONS, {**filters, "package": "1206"}).data["count"] == 0
    assert api.get(OPTIONS, {**filters, "parameter_unit": "V"}).status_code == 400
