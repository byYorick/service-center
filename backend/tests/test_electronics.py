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
