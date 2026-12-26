from decimal import Decimal

import pytest
from django.utils import timezone

from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision
from apps.orders.models import ClosureType, OrderPart, OrderStatus
from apps.orders.services import requirements
from apps.quality.selectors import repair_digest
from apps.warehouse.models import MovementKind, RepairKit, StockMovement, StockReservation
from apps.warehouse.services import stock
from tests.factories import (
    OrderPartFactory,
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


def test_confirming_used_alternative_checks_order_and_keeps_stock_unchanged(api_client):
    user = make_admin()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    line = OrderPartFactory(order=order)
    original = PartFactory()
    api_client.force_authenticate(user)
    catalog = "/api/v1/part-alternatives/"
    created = api_client.post(
        catalog,
        {"part": original.pk, "replacement": line.lot.part_id, "source": "Паспорт"},
        format="json",
    )
    alternative = created.data["id"]
    path = f"/api/v1/orders/{order.pk}/parts/{line.pk}/alternative/"
    assert api_client.patch(path, {"alternative": alternative}).data["code"] == (
        "alternative_not_applicable"
    )
    assert (
        api_client.put(
            catalog + f"{alternative}/",
            {"status": "verified", "source": "Паспорт", "conditions": "Совпадает распиновка"},
        ).status_code
        == 200
    )
    before = repair_digest(order)
    api_client.force_authenticate(make_technician())
    assert api_client.patch(path, {"alternative": alternative}).status_code == 404
    api_client.force_authenticate(user)
    for _ in range(2):
        marked = api_client.patch(path, {"alternative": alternative})
        assert marked.status_code == 200 and marked.data["alternative"] == alternative
    assert repair_digest(order) != before
    assert not StockMovement.objects.exists()
    order.status = OrderStatus.ISSUED
    order.closure_type = ClosureType.REPAIR
    order.closed_at = timezone.now()
    order.save(update_fields=("status", "closure_type", "closed_at"))
    assert (
        api_client.patch(path, {"alternative": None}, format="json").data["code"] == "order_closed"
    )
    result = api_client.get("/api/v1/reports/electronics/").data["activity"]
    assert result["alternative_orders"] == result["alternative_lines"] == 1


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
    for base in (0, 1):
        stale = api_client.post(
            "/api/v1/repair-kits/", {**data, "base_version": base}, format="json"
        )
        assert stale.status_code == 409
        assert stale.data["code"] == "kit_conflict"
    assert first.data["items"][0]["part_name"] == part.name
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


def test_repair_kit_publication_replays_only_identical_requests(api_client):
    api_client.force_authenticate(make_admin())
    url = "/api/v1/repair-kits/"
    payload = {
        "code": "power",
        "name": "Питание",
        "items": [{"part": PartFactory().pk, "quantity": "0.125"}],
        "base_version": 0,
    }
    options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "publish-power"}
    original = api_client.post(url, payload, **options)
    assert original.status_code == 201
    replay = api_client.post(url, payload, **options)
    assert replay.status_code == 201
    assert replay.data == original.data
    changed = {**payload, "base_version": 1, "name": "Другая версия"}
    conflict = api_client.post(url, changed, **options)
    assert conflict.status_code == 409
    assert conflict.data["code"] == "idempotency_conflict"
    assert RepairKit.objects.get(code="power").version == 1


def test_repair_kit_duplicate_does_not_replace_published_version(api_client):
    api_client.force_authenticate(make_admin())
    url = "/api/v1/repair-kits/"
    part = PartFactory()
    item = {"part": part.pk, "quantity": "1"}
    payload = {"code": "kit", "name": "Комплект", "items": [item]}
    original = api_client.post(url, payload, format="json")
    assert original.status_code == 201
    duplicate = {**payload, "base_version": 1, "items": [item, {**item, "quantity": "2"}]}
    rejected = api_client.post(url, duplicate, format="json")
    assert rejected.status_code == 400
    assert rejected.data["code"] == "invalid_repair_catalog"
    assert api_client.get(url).data["results"] == [original.data]


def test_repair_kit_requires_matching_board_revision(api_client):
    api_client.force_authenticate(make_admin())
    model = EquipmentModel.objects.create(manufacturer="Завод", name="Блок питания")
    revision = EquipmentRevision.objects.create(equipment_model=model, code="R1")
    board = BoardRevision.objects.create(equipment_revision=revision, pcb_code="PCB", version="1")
    other = BoardRevision.objects.create(equipment_revision=revision, pcb_code="PCB", version="2")
    payload = {
        "code": "kit",
        "name": "Комплект",
        "board": board.pk,
        "items": [{"part": PartFactory().pk, "quantity": "1"}],
    }
    kit = api_client.post("/api/v1/repair-kits/", payload, format="json")
    assert kit.status_code == 201
    for target in (None, other):
        order = RepairOrderFactory(board_revision=target)
        url = f"/api/v1/orders/{order.pk}/repair-kits/"
        rejected = api_client.post(url, {"kit": kit.data["id"]})
        assert rejected.status_code == 409
        assert rejected.data["code"] == "kit_board_mismatch"
        assert not order.part_requirements.exists()

    order = RepairOrderFactory(board_revision=board)
    url = f"/api/v1/orders/{order.pk}/repair-kits/"
    assert api_client.post(url, {"kit": kit.data["id"]}).status_code == 201
    assert order.part_requirements.get().comment == "Комплект kit · версия 1"


def test_repair_kit_inactive_second_item_rolls_back_first_requirement(api_client):
    api_client.force_authenticate(make_admin())
    order = RepairOrderFactory()
    parts = PartFactory.create_batch(2)
    payload = {
        "code": "kit",
        "name": "Комплект",
        "items": [{"part": part.pk, "quantity": "1"} for part in parts],
    }
    kit = api_client.post("/api/v1/repair-kits/", payload, format="json")
    assert kit.status_code == 201
    parts[1].is_active = False
    parts[1].save(update_fields=["is_active"])
    url = f"/api/v1/orders/{order.pk}/repair-kits/"
    rejected = api_client.post(url, {"kit": kit.data["id"]})
    assert rejected.status_code == 400
    assert rejected.data["code"] == "inactive_part"
    assert not order.part_requirements.exists()
    assert not StockReservation.objects.exists()
    assert not StockMovement.objects.exists()
