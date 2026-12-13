import pytest

from apps.warehouse.services.components import update_component
from tests.factories import PartFactory, RepairOrderFactory, make_admin, make_technician

pytestmark = pytest.mark.django_db


def test_global_search_does_not_count_or_list_other_technicians_orders(api_client):
    technician = make_technician()
    other = make_technician()
    assigned = RepairOrderFactory(technician=technician)
    hidden = RepairOrderFactory(technician=other)
    for order in (assigned, hidden):
        order.device.serial_number = "SEARCH-120"
        order.device.save(update_fields=("serial_number",))

    api_client.force_authenticate(technician)
    endpoint = "/api/v1/global-search/"
    response = api_client.get(endpoint, {"q": "SEARCH-120"})
    assert response.status_code == 200
    assert [row["id"] for row in response.data["orders"]] == [assigned.pk]
    assert set(response.data) == {"orders", "parts", "locations", "equipment"}

    api_client.force_authenticate(make_admin())
    assert {row["id"] for row in api_client.get(endpoint, {"q": "SEARCH"}).data["orders"]} == {
        assigned.pk,
        hidden.pk,
    }


def test_global_search_returns_both_parts_with_shared_marking(api_client):
    parts = PartFactory.create_batch(2)
    for part in parts:
        update_component(part_id=part.pk, data={"markings": ["AZ", "AZ-Q"]})
    api_client.force_authenticate(make_technician())
    result = api_client.get("/api/v1/global-search/", {"q": "AZ"})
    assert {row["id"] for row in result.data["parts"]} == {part.pk for part in parts}
