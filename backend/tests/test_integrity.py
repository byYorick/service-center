"""Тест целостности после сквозных операций (слой 15)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db.models import Sum

from apps.finance.models import CashDirection, CashKind, CashTransaction, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.orders import selectors as order_selectors
from apps.orders.models import OrderStatus, RepairOrder
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import works as works_service
from apps.trade.services import sales as sales_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, StockLot, StockMovement
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    SupplierFactory,
    UserFactory,
    WorkTypeFactory,
    make_receptionist,
    service_main_warehouse,
)
from tests.factories.orders import record_passed_quality


def _assert_lot_balances_non_negative() -> None:
    for lot in StockLot.objects.all():
        rows = (
            StockMovement.objects.filter(lot=lot)
            .values("warehouse_id", "owner_id")
            .annotate(balance=Sum("quantity"))
        )
        for row in rows:
            assert row["balance"] >= 0, (
                f"Отрицательный остаток lot={lot.pk} "
                f"warehouse={row['warehouse_id']} owner={row['owner_id']}: {row['balance']}"
            )


def _assert_cash_matches_operations() -> None:
    expected = cash_service.balance()
    qs = CashTransaction.objects.exclude(kind=CashKind.DEPOSIT_APPLIED)
    incoming = qs.filter(direction=CashDirection.IN).aggregate(s=Sum("amount"))["s"] or Decimal("0")
    outgoing = qs.filter(direction=CashDirection.OUT).aggregate(s=Sum("amount"))["s"] or Decimal(
        "0"
    )
    assert expected == incoming - outgoing


def _assert_order_totals_match_lines() -> None:
    for order in RepairOrder.objects.all():
        totals = order_selectors.order_totals(order=order)
        works = sum((w.price * w.quantity for w in order.works.all()), Decimal("0"))
        parts = sum(
            (p.price * p.quantity for p in order.parts.filter(is_consignment=False)),
            Decimal("0"),
        )
        assert totals.works_total == works
        assert totals.parts_total == parts


@pytest.mark.django_db
def test_integrity_after_mixed_scenario_flow() -> None:
    """После смешанного потока остатки ≥0, касса сходится, суммы заказов = позиции."""
    receptionist = make_receptionist()
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()
    device = DeviceFactory(client=client)

    # Закупка + продажа.
    part = PartFactory(sale_price="150.00")
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition=LotCondition.NEW,
                quantity="5",
                unit_cost="40.00",
                sale_price="150.00",
            )
        ],
    )
    posted_purchase = post_purchase(purchase=purchase, user=user)
    lot = posted_purchase.items.get().lot

    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=lot, quantity="2", price="150.00")
    sales_service.post(sale=sale, user=user)

    # Ремонт с работой и запчастью.
    order = orders_service.create(
        client=client,
        device=device,
        defect_declared="Интеграция",
        receptionist=receptionist,
    )
    parts_service.add_part(order=order, lot=lot, quantity="1", price="150.00", user=receptionist)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="800.00"),
        user=receptionist,
    )
    for to_status in (
        OrderStatus.DIAGNOSTICS,
        OrderStatus.APPROVAL,
        OrderStatus.IN_REPAIR,
        OrderStatus.QUALITY_CHECK,
    ):
        order = orders_service.transition(order=order, to_status=to_status, user=receptionist)
    record_passed_quality(order)
    order = orders_service.transition(order=order, to_status=OrderStatus.READY, user=receptionist)
    money = order_selectors.order_money(order=order)
    payments_service.pay_order(
        order=order,
        amount=str(money.debt),
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=receptionist,
    )
    orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=receptionist)

    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("2")
    _assert_lot_balances_non_negative()
    _assert_cash_matches_operations()
    _assert_order_totals_match_lines()
