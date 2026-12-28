from __future__ import annotations

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderStatus
from apps.orders.services import requirements
from apps.trade.services.placements import PlacementInput
from apps.trade.services.purchases import PurchaseItemInput, create_draft, post, update_draft, void
from apps.trade.services.supply import confirm_request, create_receipt, create_request
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import StockReservation, StorageLocationKind
from apps.warehouse.services.storage_locations import create_location, system_location
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    WarehouseFactory,
    make_receptionist,
    make_storekeeper,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1"


def _cell(code: str, warehouse=None):
    return create_location(
        warehouse=warehouse or service_main_warehouse(),
        code=code,
        name=f"Ячейка {code}",
        kind="cell",
        parent=None,
    )


def _item(*, part=None, quantity="60", placements=()):
    return PurchaseItemInput(
        part=part or PartFactory(),
        condition="new",
        quantity=quantity,
        unit_cost="10.00",
        placements=tuple(placements),
    )


def _auth(user) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}


def test_post_without_placements_keeps_unplaced_receipt() -> None:
    user = make_storekeeper()
    warehouse = service_main_warehouse()
    purchase = create_draft(supplier=SupplierFactory(), user=user, items=[_item(quantity="3")])
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    unplaced = system_location(warehouse)
    assert stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None) == Decimal("3")
    assert stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, location=unplaced
    ) == Decimal("3")


def test_split_receipt_places_stock_and_keeps_reservation() -> None:
    user = make_storekeeper()
    warehouse = service_main_warehouse()
    first, second = _cell("R-001"), _cell("R-002")
    part = PartFactory()
    order = RepairOrderFactory(status=OrderStatus.AWAITING_PARTS)
    need = requirements.create_requirement(
        order=order, part=part, quantity="15", comment="ремонт", user=user
    )
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition="new",
                quantity="60",
                unit_cost="10.00",
                reserved_for_order=order,
                placements=(
                    PlacementInput(location=first, quantity="40"),
                    PlacementInput(location=second, quantity="20"),
                ),
            )
        ],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, location=first
    ) == Decimal("40")
    assert stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, location=second
    ) == Decimal("20")
    reserved = sum(
        (row.reserved for row in StockReservation.objects.filter(lot=lot)),
        Decimal("0"),
    )
    assert reserved == Decimal("15")
    assert need.quantity == Decimal("15")
    free = stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None, available_only=True)
    assert free == Decimal("45")


def test_remainder_goes_to_unplaced() -> None:
    user = make_storekeeper()
    warehouse = service_main_warehouse()
    cell = _cell("R-010")
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(quantity="10", placements=(PlacementInput(location=cell, quantity="4"),))],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, location=cell
    ) == Decimal("4")
    assert stock_selectors.lot_balance(
        lot, warehouse=warehouse, owner=None, location=system_location(warehouse)
    ) == Decimal("6")


@pytest.mark.parametrize(
    ("factory", "match"),
    [
        (lambda warehouse: system_location(warehouse, StorageLocationKind.QUARANTINE), "Карантин"),
        (lambda warehouse: _cell("OTHER-1", WarehouseFactory()), "другому складу"),
    ],
)
def test_rejects_quarantine_and_foreign_warehouse(factory, match) -> None:
    user = make_storekeeper()
    warehouse = service_main_warehouse()
    location = factory(warehouse)
    with pytest.raises(BusinessRuleViolation, match=match):
        create_draft(
            supplier=SupplierFactory(),
            user=user,
            items=[_item(placements=(PlacementInput(location=location, quantity="1"),))],
        )


def test_rejects_placement_over_quantity_and_duplicate_cell() -> None:
    user = make_storekeeper()
    cell = _cell("R-020")
    with pytest.raises(BusinessRuleViolation, match="превышает"):
        create_draft(
            supplier=SupplierFactory(),
            user=user,
            items=[_item(quantity="2", placements=(PlacementInput(location=cell, quantity="3"),))],
        )
    with pytest.raises(BusinessRuleViolation, match="повторно"):
        create_draft(
            supplier=SupplierFactory(),
            user=user,
            items=[
                _item(
                    quantity="4",
                    placements=(
                        PlacementInput(location=cell, quantity="1"),
                        PlacementInput(location=cell, quantity="1"),
                    ),
                )
            ],
        )


def test_void_requires_stock_at_original_addresses() -> None:
    user = make_storekeeper()
    warehouse = service_main_warehouse()
    first, second = _cell("R-030"), _cell("R-031")
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            _item(
                quantity="6",
                placements=(
                    PlacementInput(location=first, quantity="4"),
                    PlacementInput(location=second, quantity="2"),
                ),
            )
        ],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    from apps.warehouse.services.stock import move

    move(
        lot=lot,
        from_warehouse=warehouse,
        to_warehouse=warehouse,
        quantity=Decimal("1"),
        owner=None,
        document_ref="transfer:placement-void",
        user=user,
        from_location=first,
        to_location=second,
        comment="перенос",
    )
    with pytest.raises(BusinessRuleViolation) as exc:
        void(purchase=posted, user=user, reason="ошибка")
    assert exc.value.code == "purchase_lot_consumed"

    posted_ok = post(
        purchase=create_draft(
            supplier=SupplierFactory(),
            user=user,
            items=[
                _item(
                    quantity="6",
                    placements=(
                        PlacementInput(location=first, quantity="4"),
                        PlacementInput(location=second, quantity="2"),
                    ),
                )
            ],
        ),
        user=user,
    )
    voided = void(purchase=posted_ok, user=user, reason="ошибка")
    lot_ok = voided.items.get().lot
    assert stock_selectors.lot_balance(lot_ok, warehouse=warehouse, owner=None) == Decimal("0")


def test_request_receipt_allows_placement_update_only() -> None:
    user = make_storekeeper()
    part, supplier = PartFactory(), SupplierFactory()
    from datetime import date

    request = create_request(
        supplier=supplier,
        expected_on=date.today(),
        comment="",
        items=[{"part": part, "quantity": "5"}],
        user=user,
    )
    confirm_request(request)
    draft = create_receipt(
        request=request,
        rows=[{"item": request.items.get().pk, "quantity": "5", "unit_cost": "12.00"}],
        user=user,
    )
    cell = _cell("R-040")
    item = draft.items.get()
    updated = update_draft(
        purchase=draft,
        items=[
            PurchaseItemInput(
                part=part,
                condition=item.condition,
                quantity=item.quantity,
                unit_cost=item.unit_cost,
                sale_price=item.sale_price,
                reserved_for_order=item.reserved_for_order,
                request_item=item.request_item,
                placements=(PlacementInput(location=cell, quantity="5"),),
            )
        ],
    )
    assert updated.items.get().placements.get().location_id == cell.pk
    with pytest.raises(BusinessRuleViolation) as exc:
        update_draft(
            purchase=draft,
            items=[
                PurchaseItemInput(
                    part=part,
                    condition=item.condition,
                    quantity="4",
                    unit_cost=item.unit_cost,
                    placements=(PlacementInput(location=cell, quantity="4"),),
                )
            ],
        )
    assert exc.value.code == "receipt_lines_locked"


def test_purchase_placement_api_roundtrip() -> None:
    api = APIClient()
    storekeeper = make_storekeeper(username="sk-place")
    receptionist = make_receptionist(username="re-place")
    supplier = SupplierFactory()
    part = PartFactory()
    cell = _cell("R-050")
    payload = {
        "supplier": supplier.pk,
        "items": [
            {
                "part": part.pk,
                "condition": "new",
                "quantity": "8",
                "unit_cost": "11.00",
                "placements": [{"location": cell.pk, "quantity": "5"}],
            }
        ],
    }
    denied = api.post(f"{BASE}/purchases/", payload, format="json", **_auth(receptionist))
    assert denied.status_code == 403
    created = api.post(f"{BASE}/purchases/", payload, format="json", **_auth(storekeeper))
    assert created.status_code == 201, created.data
    item = created.data["items"][0]
    assert item["placements"][0]["location"] == cell.pk
    assert item["unplaced_quantity"] == "3.000"
    posted = api.post(
        f"{BASE}/purchases/{created.data['id']}/post/", {}, format="json", **_auth(storekeeper)
    )
    assert posted.status_code == 200, posted.data
    lot = posted.data["items"][0]["lot"]
    locations = api.get(f"{BASE}/lots/{lot}/locations/", **_auth(storekeeper))
    assert locations.status_code == 200
    codes = {row["location_code"] for row in locations.data}
    assert cell.code in codes
