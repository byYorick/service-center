from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from apps.orders.models import OrderStatus
from apps.orders.services import requirements
from apps.trade.supply_selectors import deficit_rows
from apps.warehouse.models import MovementKind
from apps.warehouse.services import stock
from apps.warehouse.services.components import update_component
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    StockLotFactory,
    make_admin,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db


def _receive_part(*, part, warehouse, user):
    lot = StockLotFactory(part=part)
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="5",
        kind=MovementKind.OPENING_IN,
        document_ref="opening:completion",
        user=user,
    )
    return lot


@pytest.mark.parametrize(
    ("route", "field"),
    (
        ("/api/v1/stock/", "warehouse"),
        ("/api/v1/stock/", "category"),
        ("/api/v1/stock/", "owner"),
        ("/api/v1/stock/", "part"),
        ("/api/v1/lots/", "warehouse"),
        ("/api/v1/lots/", "part"),
    ),
)
def test_invalid_stock_filters_return_validation_error(api_client, route, field):
    api_client.force_authenticate(make_admin())
    response = api_client.get(route, {field: "invalid-id"})
    assert response.status_code == 400
    assert field in response.data["fields"]


def test_replenishment_sees_all_reserved_and_parts_without_movements(api_client):
    user = make_admin()
    api_client.force_authenticate(user)
    warehouse = service_main_warehouse()
    part, unused = PartFactory.create_batch(2, min_stock=Decimal("2"))
    lot = _receive_part(part=part, warehouse=warehouse, user=user)
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    need = requirements.create_requirement(
        order=order,
        part=part,
        quantity="5",
        comment="",
        user=user,
    )
    requirements.reserve_for_requirement(requirement=need, lot=lot, quantity="5", user=user)
    assert deficit_rows([part])[0]["suggested"] == Decimal("2")
    results = api_client.get("/api/v1/reports/below-min-stock/", {"warehouse": warehouse.pk})
    assert results.status_code == 200
    assert {row["part_id"] for row in results.data["results"]} >= {part.pk, unused.pk}
    row = next(item for item in results.data["results"] if item["part_id"] == part.pk)
    assert (row["quantity"], row["reserved_quantity"], row["available_quantity"]) == (
        "5.000",
        "5.000",
        "0.000",
    )
    assert row["deficit"] == "0.000" and row["available_deficit"] == "2.000"
    stock_result = api_client.get("/api/v1/stock/", {"only_below_available_min": "true"})
    stock_row = next(item for item in stock_result.data["results"] if item["part"] == part.pk)
    assert stock_row["available_deficit"] == "2.000" and not stock_row["below_min"]
    dashboard = api_client.get("/api/v1/reports/dashboard/")
    assert dashboard.data["below_min_stock"] == len(results.data["results"])
    sheet = load_workbook(
        BytesIO(
            api_client.get(
                "/api/v1/reports/below-min-stock/", {"format": "xlsx", "warehouse": warehouse.pk}
            ).content
        )
    ).active
    headers, *sheet_rows = sheet.values
    exported = next(
        dict(zip(headers, cells, strict=True)) for cells in sheet_rows if cells[0] == part.pk
    )
    assert exported["available_deficit"] == "2.000"

    reservation = requirements.order_reservations(order).get()
    requirements.resolve(
        requirement=need,
        reservation=reservation,
        operation="release",
        quantity="5",
        user=user,
    )
    assert deficit_rows([part])[0]["suggested"] == Decimal("2")
    response = api_client.get("/api/v1/reports/below-min-stock/")
    assert part.pk not in {item["part_id"] for item in response.data["results"]}


@pytest.mark.parametrize("needle", ["NS358A-X", "AZ"])
def test_stock_search_reuses_component_identifiers_without_counting_movements_twice(
    api_client, needle
):
    user = make_admin()
    api_client.force_authenticate(user)
    warehouse = service_main_warehouse()
    part = PartFactory()
    _receive_part(part=part, warehouse=warehouse, user=user)
    update_component(part_id=part.pk, data={"mpn": "NS358A-X", "markings": ["AZ", "AZ-A"]})
    assert api_client.get("/api/v1/parts/", {"search": needle}).data["count"] == 1
    response = api_client.get("/api/v1/stock/", {"search": needle, "warehouse": warehouse.pk})
    assert response.status_code == 200
    assert [(row["part"], row["quantity"]) for row in response.data["results"]] == [
        (part.pk, "5.000")
    ]


def test_stock_pages_unique_parts_and_keeps_exact_total_stock_value(api_client):
    user = make_admin()
    warehouse = service_main_warehouse()
    parts = PartFactory.create_batch(3)
    receipts = (
        (parts[0], "1.25", "2"),
        (parts[0], "2.00", "1"),
        (parts[1], "4.20", "3"),
    )
    for part, cost, quantity in receipts:
        stock.receive(
            lot=StockLotFactory(part=part, unit_cost=cost),
            warehouse=warehouse,
            quantity=quantity,
            kind=MovementKind.OPENING_IN,
            document_ref="opening:stock-list",
            user=user,
        )
    api_client.force_authenticate(user)
    for page, part, expected_cost in ((1, parts[0], "1.50"), (2, parts[1], "4.20")):
        result = api_client.get("/api/v1/stock/", {"page": page, "page_size": 1})
        assert result.status_code == 200 and result.data["count"] == 2, result.data
        assert result.data["stock_value"] == "17.10"
        (row,) = result.data["results"]
        assert (row["part"], row["quantity"], row["unit_cost_avg"]) == (
            part.pk,
            "3.000",
            expected_cost,
        )
