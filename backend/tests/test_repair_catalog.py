from decimal import Decimal

import pytest

from apps.orders.models import OrderPart
from apps.orders.services import requirements
from apps.warehouse.models import MovementKind, StockMovement, StockReservation
from apps.warehouse.services import stock
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    StockLotFactory,
    make_admin,
    make_technician,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db


def test_alternative_is_directional_and_requires_conditions_for_verification(api_client):
    part, replacement = PartFactory.create_batch(2)
    payload = {"part": part.pk, "replacement": replacement.pk, "source": "Паспорт компонента"}
    api_client.force_authenticate(make_technician())
    assert api_client.post("/api/v1/part-alternatives/", payload).status_code == 403
    api_client.force_authenticate(make_admin())
    created = api_client.post("/api/v1/part-alternatives/", payload)
    assert created.status_code == 201
    assert created.data["status"] == "candidate"
    assert api_client.get("/api/v1/part-alternatives/", {"part": replacement.pk}).data["count"] == 0
    assert (
        api_client.post("/api/v1/part-alternatives/", payload).data["code"] == "alternative_exists"
    )

    url = f"/api/v1/part-alternatives/{created.data['id']}/"
    review = {"status": "verified", "source": payload["source"]}
    assert api_client.put(url, review).status_code == 400
    verified = api_client.put(url, {**review, "conditions": "Совпадает распиновка"})
    assert verified.status_code == 200
    assert verified.data["status"] == "verified"


def test_repair_kit_preview_and_application_do_not_write_off_stock(api_client):
    user = make_admin()
    order = RepairOrderFactory()
    part, missing = PartFactory.create_batch(2)
    lot = StockLotFactory(part=part)
    warehouse = service_main_warehouse()
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="3",
        kind=MovementKind.OPENING_IN,
        document_ref="opening:kit",
        user=user,
    )
    need = requirements.create_requirement(
        order=order, part=part, quantity="2", comment="", user=user
    )
    requirements.reserve_for_requirement(requirement=need, lot=lot, quantity="2", user=user)

    api_client.force_authenticate(user)
    data = {
        "code": "kit",
        "name": "Комплект",
        "items": [
            {"part": part.pk, "quantity": "2"},
            {"part": missing.pk, "quantity": "1"},
        ],
    }
    first = api_client.post("/api/v1/repair-kits/", data, format="json")
    assert first.status_code == 201
    second = api_client.post(
        "/api/v1/repair-kits/", {**data, "name": "Новая версия"}, format="json"
    )
    assert second.data["version"] == 2
    assert first.data["version"] == 1
    kit = first.data["id"]
    availability = api_client.get(f"/api/v1/repair-kits/{kit}/availability/")
    assert [row["available"] for row in availability.data] == ["1.000", "0.000"]

    assert StockMovement.objects.count() == 1
    url = f"/api/v1/orders/{order.pk}/repair-kits/"
    api_client.force_authenticate(make_technician())
    assert api_client.post(url, {"kit": kit}).status_code == 404
    api_client.force_authenticate(user)
    for _ in range(2):
        result = api_client.post(url, {"kit": kit}, HTTP_IDEMPOTENCY_KEY="kit-order")
        assert result.status_code == 201
        assert len(result.data) == 2
    assert list(order.part_requirements.order_by("pk").values_list("quantity", flat=True)) == [
        Decimal("2"),
        Decimal("2"),
        Decimal("1"),
    ]
    assert StockMovement.objects.count() == 1
    assert StockReservation.objects.count() == 1
    assert OrderPart.objects.count() == 0
