from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import Part, PartCategory, PartParameterDefinition, StorageLocation
from apps.warehouse.services.catalog import create_part, update_part
from apps.warehouse.services.component_parameters import UNITS
from tests.factories import make_storekeeper
from tests.factories.catalogs import SupplierFactory, WarehouseFactory

pytestmark = pytest.mark.django_db


def test_templates_and_numbering():
    definitions = PartParameterDefinition.objects.in_bulk(field_name="code")
    templates = PartCategory.objects.exclude(template=[])
    assert definitions["sc_temp"].kind == "range"
    assert templates.count() == 43
    for category in templates:
        assert category.prefix
        assert all(definitions[code].unit in UNITS for code in category.template)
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
