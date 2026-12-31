from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps
from django.db import connection
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import (
    Part,
    PartCategory,
    PartParameterDefinition,
    PartParameterValue,
    StorageLocation,
)
from apps.warehouse.services.catalog import create_part, update_part
from apps.warehouse.services.component_parameters import UNITS
from tests.factories import make_storekeeper
from tests.factories.catalogs import SupplierFactory, WarehouseFactory

pytestmark = pytest.mark.django_db


def test_templates_and_numbering():
    definitions = PartParameterDefinition.objects.in_bulk(field_name="code")
    templates = PartCategory.objects.exclude(template=[]).exclude(prefix="")
    assert definitions["sc_temp"].kind == "range"
    assert definitions["sc_idiam"].unit == "mm"
    assert templates.count() == 43
    for category in templates:
        assert category.prefix
        assert all(definitions[code].unit in UNITS for code in category.template)
    assert definitions["sc_material"].kind == "text"
    assert definitions["sc_rpm"].unit == "rpm"
    create_part(name="Архив", article="R-000001")
    resistor = create_part(name="Резистор", category=PartCategory.objects.get(name="SMD-резисторы"))
    assert resistor.sku == "R-000002"
    child = PartCategory.objects.create(name="Свои", parent=resistor.category)
    assert create_part(name="Новый", category=child).article == "R-000003"
    with pytest.raises(BusinessRuleViolation):
        create_part(name="Без категории")


def test_card_and_supplier_search():
    api = APIClient()
    api.force_authenticate(make_storekeeper())
    category = PartCategory.objects.get(name="Керамические конденсаторы")
    place = StorageLocation.objects.create(
        warehouse=WarehouseFactory(), kind="cell", code="A1", name="A"
    )
    suppliers = [SupplierFactory(), SupplierFactory()]
    codes = [{"supplier_id": s.pk, "vendor_sku": f"VN-{s.pk}"} for s in suppliers]
    card = {
        "manufacturer_name": "Murata",
        "location_ids": [place.pk],
        "vendor_codes": codes,
        "component": {
            "mpn": "GRM",
            "parameters": [{"code": "sc_c", "number": "100", "unit": "nF"}],
        },
    }
    path = "/api/v1/parts/"
    response = api.post(
        path, {"name": "100 нФ", "category_id": category.pk, "card": card}, format="json"
    )
    assert response.status_code == 201, response.data
    part = Part.objects.get(pk=response.data["id"])
    assert part.article == "C-000001"
    assert part.parameters.get().number == Decimal("0.1")
    assert part.manufacturer.name == "Murata"
    detail = api.get(f"{path}{part.pk}/component/").data
    assert detail["vendor_codes"] == [
        dict(row, supplier_name=s.name) for row, s in zip(codes, suppliers, strict=True)
    ]
    assert detail["storage_locations"][0]["code"] == "A1"
    assert (
        api.get(path, {"search": codes[0]["vendor_sku"], "category": category.parent_id}).data[
            "count"
        ]
        == 1
    )
    with pytest.raises(BusinessRuleViolation):
        create_part(name="Дубль", category=category, card=card)
    assert not Part.objects.filter(name="Дубль").exists()
    with pytest.raises(BusinessRuleViolation):
        update_part(part=part, name="Ошибка", card={"location_ids": [999999], "vendor_codes": []})
    part.refresh_from_db()
    assert part.name == "100 нФ" and part.vendor_codes.count() == 2
    assert (
        api.patch(f"{path}{part.pk}/", {"card": {"vendor_codes": [{}]}}, format="json").status_code
        == 400
    )
    response = api.patch(
        f"{path}{part.pk}/",
        {
            "card": {
                "vendor_codes": [],
                "location_ids": [],
                "component": {"parameters": [{"code": "sc_c", "remove": True}]},
            }
        },
        format="json",
    )
    assert response.status_code == 200
    assert not part.storage_locations.exists()
    assert not part.vendor_codes.exists()
    assert not part.parameters.exists()


def test_create_part_with_cell():
    from apps.clients.selectors import service_main_warehouse
    from apps.warehouse.models import StockMovement

    api = APIClient()
    api.force_authenticate(make_storekeeper())
    root = PartCategory.objects.get(name="SMD-резисторы")
    child = PartCategory.objects.create(name="Свои", parent=root)
    warehouse = service_main_warehouse()

    def create(**options):
        return api.post(
            "/api/v1/parts/", {"name": "Деталь", "category_id": child.pk, **options}, format="json"
        )

    first = create(cell_code=" r-001 ")
    assert first.status_code == 201, first.data
    assert first.data["cell_codes"] == ["R-001"]
    cell = Part.objects.get(pk=first.data["id"]).storage_locations.get()
    assert cell.warehouse == warehouse and cell.kind == "cell" and cell.barcode
    again = create(cell_code="R-001")
    assert Part.objects.get(pk=again.data["id"]).storage_locations.get() == cell
    StorageLocation.objects.create(warehouse=warehouse, code="R-002", kind="bin", name="Коробка")
    assert create(generate_cell=True).data["cell_codes"] == ["R-003"]
    assert create(generate_cell=True).data["cell_codes"] == ["R-004"]
    cap = PartCategory.objects.get(name="Керамические конденсаторы")
    assert create(category_id=cap.pk, generate_cell=True).data["cell_codes"] == ["C-001"]
    count = Part.objects.count()
    for options in [
        {"cell_code": "R-002"},
        {"cell_code": "quarantine"},
        {"cell_code": "?"},
        {"cell_code": "ABC", "generate_cell": True},
        {"cell_code": "A1", "card": {"location_ids": [cell.pk]}},
        {
            "cell_code": "BAD",
            "card": {"vendor_codes": [{"supplier_id": 999999, "vendor_sku": "X"}]},
        },
    ]:
        assert create(**options).status_code == 400
    assert Part.objects.count() == count
    assert not StorageLocation.objects.filter(code="BAD").exists()
    assert not StockMovement.objects.exists()


def test_spare_part_card_shows_template_specs():
    seed = import_module("apps.warehouse.migrations.0013_spare_part_specs").seed

    class Editor:
        connection = connection

    category = PartCategory.objects.create(name="Общие")
    seed(apps, Editor())
    category.refresh_from_db()
    assert category.template[:3] == ["sc_idiam", "sc_section", "sc_od"]
    api = APIClient()
    api.force_authenticate(make_storekeeper())
    created = api.post(
        "/api/v1/parts/",
        {"name": "Прокладка", "category_id": category.pk},
        format="json",
    )
    assert created.status_code == 201, created.data
    detail = api.get(f"/api/v1/parts/{created.data['id']}/component/").data
    assert [item["code"] for item in detail["definitions"][:3]] == [
        "sc_idiam",
        "sc_section",
        "sc_od",
    ]
    saved = api.patch(
        f"/api/v1/parts/{created.data['id']}/component/",
        {
            "parameters": [
                {"code": "sc_idiam", "number": "29.74", "unit": "mm"},
                {"code": "sc_section", "number": "3.53", "unit": "mm"},
            ]
        },
        format="json",
    )
    assert saved.status_code == 200, saved.data
    listed = api.get("/api/v1/parts/", {"search": created.data["article"]}).data["results"][0]
    assert listed["specs"] == ["29.74 mm", "3.53 mm"]
    assert PartParameterValue.objects.filter(part_id=created.data["id"]).count() == 2
    category.template = ["sc_size"]
    category.save(update_fields=["template"])
    seed(apps, Editor())
    category.refresh_from_db()
    assert category.template == ["sc_size"]


def _resistor_card(package: str, number: str, unit: str = "Ω") -> dict:
    return {
        "cell_by_resistance": True,
        "component": {
            "package": package,
            "parameters": [{"code": "sc_r", "number": number, "unit": unit}],
        },
    }


def test_br01_same_resistance_shares_address_but_not_inventory():
    from apps.trade.services.placements import suggested_locations
    from apps.warehouse.models import MovementKind, StockMovement
    from apps.warehouse.selectors import lot_balance
    from apps.warehouse.services import stock

    user = make_storekeeper()
    api = APIClient()
    api.force_authenticate(user)
    category = PartCategory.objects.get(name="SMD-резисторы")
    path = "/api/v1/parts/"
    payload = {"name": "Резистор", "category_id": category.pk}
    parts = []
    for package, number, unit in [("0603", "4.7", "kΩ"), ("0805", "4700", "Ω")]:
        card = _resistor_card(package, number, unit)
        saved = api.post(path, {**payload, "card": card}, format="json")
        assert saved.status_code == 201, saved.data
        assert saved.data["cell_codes"] == ["R-4700-OHM"]
        assert saved.data["package"] == package
        parts.append(Part.objects.get(pk=saved.data["id"]))
    assert parts[0].sku != parts[1].sku
    cell = parts[0].storage_locations.get()
    assert cell.barcode and suggested_locations(parts[1]) == [cell]
    assert not StockMovement.objects.exists()
    lots = []
    for part, qty in zip(parts, ["12", "8"], strict=True):
        lot, _ = stock.receive_opening(
            part=part,
            warehouse=cell.warehouse,
            location=cell,
            quantity=qty,
            unit_cost="1.00",
            document_ref=f"opening:{part.pk}",
            user=user,
        )
        lots.append(lot)
    stock.issue(
        lot=lots[0],
        warehouse=cell.warehouse,
        location=cell,
        quantity="3",
        kind=MovementKind.ORDER_OUT,
        document_ref="order:1",
        user=user,
    )
    assert [lot_balance(lot, location=cell) for lot in lots] == [Decimal("9"), Decimal("8")]
    changed = api.patch(
        f"{path}{parts[1].pk}/", {"card": _resistor_card("0805", "470", "mΩ")}, format="json"
    )
    assert changed.status_code == 200 and changed.data["cell_codes"] == ["R-0.47-OHM"]
    assert lot_balance(lots[1], location=cell) == Decimal("8")
    assert parts[0].storage_locations.get() == cell


def test_resistance_cell_uses_existing_parameter_and_accepts_zero():
    category = PartCategory.objects.get(name="SMD-резисторы")
    child = PartCategory.objects.create(name="Свои", parent=category)
    card = _resistor_card("1206", "0")
    card.pop("cell_by_resistance")
    part = create_part(name="Перемычка", category=child, card=card)
    update_part(part=part, card={"cell_by_resistance": True})
    assert part.storage_locations.get().code == "R-0-OHM"


def test_invalid_resistance_cell_rolls_back_card():
    resistor = PartCategory.objects.get(name="SMD-резисторы")
    capacitor = PartCategory.objects.get(name="Керамические конденсаторы")
    card = _resistor_card("0805", "100")
    other = create_part(name="Другая позиция", category=capacitor, cell_code="R-100-OHM")
    cell = other.storage_locations.get()
    for data in [
        {"category": capacitor, "card": card},
        {"card": {"cell_by_resistance": True}},
        {"card": _resistor_card("0805", "-1")},
        {"card": card, "generate_cell": True},
        {"card": card, "cell_code": "B-123"},
        {"card": {**card, "location_ids": [cell.pk]}},
        {"card": card},
    ]:
        with pytest.raises(BusinessRuleViolation) as err:
            create_part(name="Ошибка", **{"category": resistor, **data})
        assert err.value.code == "invalid_component"
    assert not Part.objects.filter(name="Ошибка").exists()
    assert not StorageLocation.objects.filter(code="B-123").exists()


def test_resistance_cell_requires_stock_permissions_on_create_and_edit():
    from django.contrib.auth.models import Permission

    from tests.factories import UserFactory

    user = UserFactory()
    user.groups.clear()
    user.user_permissions.set(
        Permission.objects.filter(
            content_type__app_label="warehouse",
            codename__in=["add_part", "change_part", "view_part"],
        )
    )
    api = APIClient()
    api.force_authenticate(user)
    category = PartCategory.objects.get(name="SMD-резисторы")
    part = create_part(name="Резистор", category=category)
    payload = {"name": "Новая", "category_id": category.pk, "card": _resistor_card("0402", "10")}
    path = "/api/v1/parts/"
    assert api.post(path, payload, format="json").status_code == 403
    assert api.patch(f"{path}{part.pk}/", payload, format="json").status_code == 403
    assert not StorageLocation.objects.filter(code="R-10-OHM").exists()
