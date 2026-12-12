import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode
from apps.orders.models import OrderStatus
from apps.warehouse.models import StockMovement
from apps.warehouse.services.storage_locations import create_location, system_location
from tests.factories import (
    DeviceFactory,
    make_receptionist,
    make_storekeeper,
    make_technician,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def _catalog():
    model = EquipmentModel.objects.create(manufacturer="Стенд", name="UPS-800", kind="ИБП")
    one = EquipmentRevision.objects.create(equipment_model=model, code="A")
    two = EquipmentRevision.objects.create(equipment_model=model, code="B")
    board = BoardRevision.objects.create(equipment_revision=one, pcb_code="PCB-22", version="1")
    fault = FaultCode.objects.create(
        equipment_model=model, equipment_revision=one, code="09", description="Код ревизии А"
    )
    return model, one, two, board, fault


def _post_order(api, device, **fields):
    response = api.post(
        BASE + "/orders/",
        {"client": device.client_id, "device": device.pk, **fields},
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.data


def test_catalog_scope_and_catalog_write_rights():
    api = APIClient()
    model, one, _, _, fault = _catalog()
    other = EquipmentModel.objects.create(manufacturer="Стенд", name="UPS-900", kind="ИБП")
    api.force_authenticate(make_technician())
    assert api.get(BASE + "/equipment-models/").status_code == 200
    assert api.post(BASE + "/equipment-models/", {"name": "Запрещено"}).status_code == 403
    api.force_authenticate(make_receptionist())
    duplicate = api.post(
        BASE + "/equipment-revisions/",
        {"equipment_model": model.pk, "code": "a"},
        format="json",
    )
    assert duplicate.status_code == 409, duplicate.data
    invalid = api.post(
        BASE + "/fault-codes/",
        {
            "equipment_model": other.pk,
            "equipment_revision": one.pk,
            "code": "09",
            "description": "Чужая ревизия",
        },
        format="json",
    )
    assert invalid.status_code == 400, invalid.data
    global_fault = api.post(
        BASE + "/fault-codes/",
        {"equipment_model": model.pk, "code": "09", "description": "Описание для всей модели"},
        format="json",
    )
    assert global_fault.status_code == 201, global_fault.data
    assert (
        api.get(BASE + f"/fault-codes/?equipment_model={model.pk}&applies_to={one.pk}").data[
            "count"
        ]
        == 2
    )
    assert (
        api.get(BASE + f"/fault-codes/?equipment_model={model.pk}&applies_to=0").data["count"] == 1
    )
    assert (
        api.patch(
            BASE + f"/fault-codes/{fault.pk}/", {"equipment_revision": None}, format="json"
        ).status_code
        == 400
    )


def test_order_keeps_revision_snapshot_and_history_respects_technician():
    api = APIClient()
    model, one, two, board, fault = _catalog()
    technician = make_technician()
    api.force_authenticate(make_receptionist())
    first = DeviceFactory(equipment_model=model, equipment_revision=one)
    second = DeviceFactory(equipment_model=model, equipment_revision=two)
    unknown = DeviceFactory(equipment_model=model)
    order_a = _post_order(api, first, technician=technician.pk)
    order_b = _post_order(api, second)
    order_unknown = _post_order(api, unknown)
    assert order_unknown["equipment_revision"] is None
    action = BASE + f"/orders/{order_a['id']}/equipment/"
    assert (
        api.patch(
            action, {"board_revision": board.pk, "fault_code": fault.pk}, format="json"
        ).status_code
        == 200
    )
    updated = api.patch(
        BASE + f"/devices/{first.pk}/", {"equipment_revision": two.pk}, format="json"
    )
    assert updated.status_code == 200, updated.data
    order_again = _post_order(api, first)
    assert order_again["equipment_revision"] == two.pk
    assert api.get(BASE + f"/orders/{order_a['id']}/").data["equipment_revision"] == one.pk
    assert {
        row["id"] for row in api.get(BASE + f"/orders/?equipment_revision={two.pk}").data["results"]
    } == {order_b["id"], order_again["id"]}
    assert {row["id"] for row in api.get(BASE + f"/orders/?device={first.pk}").data["results"]} == {
        order_a["id"],
        order_again["id"],
    }
    assert api.get(BASE + "/orders/?search=PCB-22").data["count"] == 1

    api.force_authenticate(technician)
    assert api.get(BASE + f"/orders/?equipment_model={model.pk}").data["count"] == 1
    assert (
        api.patch(
            BASE + f"/orders/{order_b['id']}/equipment/",
            {"equipment_revision": None},
            format="json",
        ).status_code
        == 404
    )
    mismatch = api.patch(
        action, {"equipment_revision": two.pk, "board_revision": board.pk}, format="json"
    )
    assert mismatch.status_code == 400, mismatch.data
    mismatch = api.patch(
        action, {"equipment_revision": two.pk, "fault_code": fault.pk}, format="json"
    )
    assert mismatch.status_code == 400, mismatch.data
    corrected = api.patch(action, {"equipment_revision": two.pk}, format="json")
    assert corrected.status_code == 200, corrected.data
    assert corrected.data["board_revision"] is None and corrected.data["fault_code"] is None


def test_intake_location_validated_for_bulk_and_closed_orders():
    api = APIClient()
    api.force_authenticate(make_receptionist())
    warehouse = service_main_warehouse()
    shelf = create_location(
        warehouse=warehouse, parent=None, kind="shelf", code="DEVICE-1", name="Приёмка"
    )
    forbidden = system_location(warehouse)
    device = DeviceFactory()
    endpoint = BASE + "/orders/"
    bad = api.post(
        endpoint,
        {
            "client": device.client_id,
            "items": [{"device": device.pk, "device_location": forbidden.pk}],
        },
        format="json",
    )
    assert bad.status_code == 400, bad.data
    assert device.orders.count() == 0
    assert [
        row["id"] for row in api.get(endpoint + "device-locations/?search=DEVICE").data["results"]
    ] == [shelf.pk]
    result = api.post(
        endpoint,
        {"client": device.client_id, "items": [{"device": device.pk, "device_location": shelf.pk}]},
        format="json",
    )
    assert result.status_code == 201, result.data
    order = result.data["items"][0]
    assert order["device_location_code"] == "DEVICE-1"
    action = endpoint + f"{order['id']}/equipment/"
    worker = make_storekeeper()
    api.force_authenticate(worker)
    assert api.patch(action, {"device_location": None}, format="json").status_code == 403
    api.force_authenticate(make_receptionist())
    assert api.patch(action, {"device_location": forbidden.pk}, format="json").status_code == 400
    device.orders.update(status=OrderStatus.ISSUED, closed_at=timezone.now())
    closed = api.patch(action, {"device_location": None}, format="json")
    assert closed.status_code == 400 and closed.data["code"] == "order_closed"
    assert device.orders.get().device_location_id == shelf.pk
    assert not StockMovement.objects.exists()
