"""Сервисные тесты подменного фонда (BR-16, BR-21..BR-27)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.documents.services.context import exchange_act_context
from apps.finance.models import CashKind, CashTransaction, Payment, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.loaners.models import (
    DepositAction,
    LoanerIssue,
    LoanerItemState,
    LoanerOrigin,
    LoanerRepair,
    LoanerRepairStatus,
    LoanerResolution,
)
from apps.loaners.services import fund as fund_service
from apps.loaners.services import issues as issues_service
from apps.loaners.services import repairs as repairs_service
from apps.orders import selectors as order_selectors
from apps.orders.models import ClosureType, OrderStatus
from apps.orders.services import orders as orders_service
from apps.orders.services import works as works_service
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from tests.factories.catalogs import PartFactory, WorkTypeFactory
from tests.factories.loaners import LoanerItemFactory
from tests.factories.orders import RepairOrderFactory
from tests.factories.users import UserFactory, make_receptionist
from tests.factories.warehouse import (
    StockLotFactory,
    exchange_fund_warehouse,
    service_main_warehouse,
)


def _due():
    return timezone.localdate() + timedelta(days=7)


@pytest.mark.django_db
def test_br21_issue_rejects_item_not_in_fund() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory(state=LoanerItemState.REPAIRING)

    with pytest.raises(BusinessRuleViolation) as exc:
        issues_service.issue(
            order=order,
            item=item,
            deposit_amount="1000.00",
            due_date=_due(),
            user=user,
        )

    assert exc.value.code == "loaner_not_in_fund"
    assert exc.value.rule == "BR-21"


@pytest.mark.django_db
def test_br21_second_issue_blocked_while_item_at_client() -> None:
    user = UserFactory()
    item = LoanerItemFactory()
    order1 = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    order2 = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    issues_service.issue(
        order=order1,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        issues_service.issue(
            order=order2,
            item=item,
            deposit_amount="0.00",
            due_date=_due(),
            user=user,
        )

    # После первой выдачи единица at_client — повторная выдача отклоняется (BR-21).
    assert exc.value.code == "loaner_not_in_fund"
    assert exc.value.rule == "BR-21"


@pytest.mark.django_db
def test_br22_zero_deposit_requires_explicit_value() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=user,
    )
    assert issue.deposit_amount == Decimal("0.00")
    assert not CashTransaction.objects.filter(kind=CashKind.DEPOSIT_IN).exists()


@pytest.mark.django_db
def test_br23_resolution_once_rejects_repeat() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="500.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_lost(issue=issue, comment="Украли", user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        issues_service.resolve_return(
            issue=issue,
            condition_on_return=LotCondition.USED,
            deposit_action=DepositAction.REFUND,
            user=user,
        )

    assert exc.value.code == "issue_already_resolved"
    assert exc.value.rule == "BR-23"


@pytest.mark.django_db
def test_br24_return_refunds_deposit_and_restores_fund() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="1500.00",
        due_date=_due(),
        user=user,
    )
    assert cash_service.deposits_on_hand() == Decimal("1500.00")

    issues_service.resolve_return(
        issue=issue,
        condition_on_return=LotCondition.USED,
        deposit_action=DepositAction.REFUND,
        user=user,
    )
    item.refresh_from_db()
    issue.refresh_from_db()
    assert issue.resolution == LoanerResolution.RETURNED
    assert item.state == LoanerItemState.IN_FUND
    assert cash_service.deposits_on_hand() == Decimal("0.00")
    assert CashTransaction.objects.filter(kind=CashKind.DEPOSIT_OUT).count() == 1


@pytest.mark.django_db
def test_br24_return_applies_deposit_to_order() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    works_service.add_work(order=order, work_type=WorkTypeFactory(price="2000.00"), user=user)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="800.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_return(
        issue=issue,
        condition_on_return=LotCondition.REFURBISHED,
        deposit_action=DepositAction.APPLY,
        user=user,
    )
    money = order_selectors.order_money(order=order)
    assert money.deposit_applied == Decimal("800.00")
    assert money.debt == Decimal("1200.00")
    assert Payment.objects.filter(order=order, kind=PaymentKind.DEPOSIT_APPLIED).count() == 1


@pytest.mark.django_db
def test_br24_damaged_return_sends_to_repairing() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="100.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_return(
        issue=issue,
        condition_on_return=LotCondition.USED,
        deposit_action=DepositAction.REFUND,
        user=user,
        needs_repair=True,
        comment="Повреждён корпус",
    )
    item.refresh_from_db()
    assert item.state == LoanerItemState.REPAIRING
    assert LoanerRepair.objects.filter(
        item=item,
        status=LoanerRepairStatus.DRAFT,
    ).exists()


@pytest.mark.django_db
def test_br25_exchange_creates_line_lot_and_applies_deposit() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    exchange_fund_warehouse()
    part = PartFactory()
    item = LoanerItemFactory(part=part, exchange_price=Decimal("4000.00"))
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="4000.00",
        due_date=_due(),
        user=user,
    )

    issues_service.resolve_exchange(issue=issue, user=user)
    item.refresh_from_db()
    order.refresh_from_db()
    issue.refresh_from_db()

    assert issue.resolution == LoanerResolution.EXCHANGED
    assert item.state == LoanerItemState.SOLD
    assert order.closure_type == ClosureType.EXCHANGE
    totals = order_selectors.order_totals(order=order)
    assert totals.loaner_total == Decimal("4000.00")
    assert totals.total == Decimal("4000.00")
    money = order_selectors.order_money(order=order)
    assert money.deposit_applied == Decimal("4000.00")
    assert money.debt == Decimal("0.00")

    lot = StockLot.objects.get(source=LotSource.EXCHANGE, part=part)
    assert lot.unit_cost == Decimal("0.00")
    assert lot.condition == LotCondition.USED
    assert lot.source_ref == f"order:{order.pk}"
    assert StockMovement.objects.filter(
        lot=lot,
        kind=MovementKind.CLIENT_IN,
        quantity=Decimal("1"),
    ).exists()


@pytest.mark.django_db
def test_exchange_refunds_deposit_above_price_without_covering_other_work() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    works_service.add_work(order=order, work_type=WorkTypeFactory(price="50.00"), user=user)
    item = LoanerItemFactory(exchange_price="80.00")
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="90.00",
        due_date=_due(),
        user=user,
        method=PaymentMethod.CARD,
    )

    resolved = issues_service.resolve_exchange(issue=issue, user=user)

    assert resolved.resolution == LoanerResolution.EXCHANGED
    money = order_selectors.order_money(order=order)
    assert money.deposit_applied == Decimal("80.00")
    assert money.debt == Decimal("50.00")
    transactions = CashTransaction.objects.filter(document_ref=f"loanerissue:{issue.pk}")
    refund = transactions.get(kind=CashKind.DEPOSIT_OUT)
    assert refund.amount == Decimal("10.00")
    assert refund.method == PaymentMethod.CARD
    assert cash_service.shift_report().deposits_on_hand == Decimal("0.00")

    printed = exchange_act_context(issue=resolved)
    assert printed["deposit_applied"] == Decimal("80.00")
    assert printed["deposit_refunded"] == Decimal("10.00")
    assert printed["settlement"] == Decimal("0.00")

    with pytest.raises(BusinessRuleViolation) as exc:
        issues_service.resolve_exchange(issue=issue, user=user)
    assert exc.value.code == "issue_already_resolved"
    assert transactions.count() == 3


@pytest.mark.django_db
def test_br26_lost_retains_deposit_and_writes_off() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="2500.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_lost(issue=issue, comment="Клиент не вернул", user=user)
    item.refresh_from_db()
    issue.refresh_from_db()
    assert issue.resolution == LoanerResolution.LOST
    assert "не вернул" in issue.comment
    assert item.state == LoanerItemState.WRITTEN_OFF
    assert cash_service.deposits_on_hand() == Decimal("2500.00")
    assert not CashTransaction.objects.filter(kind=CashKind.DEPOSIT_OUT).exists()
    assert not Payment.objects.filter(kind=PaymentKind.DEPOSIT_APPLIED).exists()


@pytest.mark.django_db
def test_br27_repair_accumulates_invested_cost() -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    item = LoanerItemFactory(invested_cost=Decimal("0.00"))
    lot = StockLotFactory(unit_cost=Decimal("100.00"))
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="5",
        kind=MovementKind.PURCHASE_IN,
        document_ref="seed",
        user=user,
    )
    work_type = WorkTypeFactory(price=Decimal("50.00"))

    repair = repairs_service.create_draft(item=item, user=user)
    item.refresh_from_db()
    assert item.state == LoanerItemState.REPAIRING

    repairs_service.add_part(repair=repair, lot=lot, quantity="2")
    repairs_service.add_work(repair=repair, work_type=work_type, quantity="1")
    repairs_service.post(repair=repair, user=user)

    item.refresh_from_db()
    repair.refresh_from_db()
    assert repair.status == LoanerRepairStatus.POSTED
    assert item.state == LoanerItemState.IN_FUND
    # 2×100 + 1×50 = 250
    assert item.invested_cost == Decimal("250.00")
    assert (
        StockMovement.objects.filter(
            document_ref=f"loanerrepair:{repair.pk}",
            kind=MovementKind.WRITE_OFF,
        ).count()
        == 1
    )
    assert stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None) == Decimal("3")

    repair2 = repairs_service.create_draft(item=item, user=user)
    repairs_service.add_work(
        repair=repair2,
        work_type=work_type,
        quantity="1",
        price="50.00",
    )
    repairs_service.post(repair=repair2, user=user)
    item.refresh_from_db()
    assert item.invested_cost == Decimal("300.00")


@pytest.mark.django_db
def test_br46_delete_draft_returns_to_fund() -> None:
    user = UserFactory()
    item = LoanerItemFactory()
    repair = repairs_service.create_draft(item=item, user=user, note="тест")
    item.refresh_from_db()
    assert item.state == LoanerItemState.REPAIRING

    repairs_service.delete_draft(repair=repair)
    item.refresh_from_db()
    assert item.state == LoanerItemState.IN_FUND
    assert not LoanerRepair.objects.filter(pk=repair.pk).exists()


@pytest.mark.django_db
def test_br46_void_reverses_stock_and_invested_cost() -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    item = LoanerItemFactory(invested_cost=Decimal("10.00"))
    lot = StockLotFactory(unit_cost=Decimal("40.00"))
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="3",
        kind=MovementKind.PURCHASE_IN,
        document_ref="seed",
        user=user,
    )
    repair = repairs_service.create_draft(item=item, user=user)
    repairs_service.add_part(repair=repair, lot=lot, quantity="1")
    repairs_service.post(repair=repair, user=user)
    item.refresh_from_db()
    assert item.invested_cost == Decimal("50.00")
    assert stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None) == Decimal("2")

    repairs_service.void(repair=repair, user=user)
    item.refresh_from_db()
    repair.refresh_from_db()
    assert repair.status == LoanerRepairStatus.VOIDED
    assert item.state == LoanerItemState.IN_FUND
    assert item.invested_cost == Decimal("10.00")
    assert stock_selectors.lot_balance(lot, warehouse=warehouse, owner=None) == Decimal("3")


@pytest.mark.django_db
def test_br46_repairing_cannot_be_issued() -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, closed_at=None)
    item = LoanerItemFactory()
    repairs_service.create_draft(item=item, user=user)
    item.refresh_from_db()
    assert item.state == LoanerItemState.REPAIRING

    with pytest.raises(BusinessRuleViolation) as exc:
        issues_service.issue(
            order=order,
            item=item,
            deposit_amount="100.00",
            due_date=_due(),
            user=user,
        )
    assert exc.value.code == "loaner_not_in_fund"
    assert exc.value.rule == "BR-21"


@pytest.mark.django_db
def test_br46_second_draft_rejected() -> None:
    user = UserFactory()
    item = LoanerItemFactory()
    repairs_service.create_draft(item=item, user=user)
    # Симулируем конфликт: draft открыт, но state снова in_fund.
    item.state = LoanerItemState.IN_FUND
    item.save(update_fields=["state", "updated_at"])

    with pytest.raises(BusinessRuleViolation) as exc:
        repairs_service.create_draft(item=item, user=user)
    assert exc.value.code == "repair_already_open"


@pytest.mark.django_db
def test_br46_post_empty_rejected() -> None:
    user = UserFactory()
    item = LoanerItemFactory()
    repair = repairs_service.create_draft(item=item, user=user)
    with pytest.raises(BusinessRuleViolation) as exc:
        repairs_service.post(repair=repair, user=user)
    assert exc.value.code == "repair_empty"


@pytest.mark.django_db
def test_br46_consignment_part_rejected() -> None:
    user = UserFactory()
    item = LoanerItemFactory()
    lot = StockLotFactory(source=LotSource.CLIENT, unit_cost=Decimal("0.00"))
    repair = repairs_service.create_draft(item=item, user=user)
    with pytest.raises(BusinessRuleViolation) as exc:
        repairs_service.add_part(repair=repair, lot=lot, quantity="1")
    assert exc.value.code == "consignment_not_allowed"


@pytest.mark.django_db
def test_br16_issue_blocked_when_loaner_pending() -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    item = LoanerItemFactory()
    issues_service.issue(
        order=order,
        item=item,
        deposit_amount="0.00",
        due_date=_due(),
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)

    assert exc.value.code == "loaner_issue_pending"
    assert exc.value.rule == "BR-16"
    order.refresh_from_db()
    assert order.status == OrderStatus.READY


@pytest.mark.django_db
def test_create_item_from_own_stock_writes_off_lot() -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    part = PartFactory()
    lot = StockLotFactory(part=part, unit_cost=Decimal("120.00"))
    stock_service.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="1",
        kind=MovementKind.PURCHASE_IN,
        document_ref="seed",
        user=user,
    )
    with pytest.raises(BusinessRuleViolation) as exc:
        fund_service.create_item(
            part=PartFactory(),
            inventory_no="OWN-1",
            exchange_price="3000.00",
            acquired_cost="0.00",
            origin=LoanerOrigin.OWN_STOCK,
            user=user,
            source_lot=lot,
        )
    assert exc.value.code == "loaner_source_lot_invalid"
    item = fund_service.create_item(
        part=part,
        inventory_no="OWN-1",
        exchange_price="3000.00",
        acquired_cost="0.00",
        origin=LoanerOrigin.OWN_STOCK,
        user=user,
        source_lot=lot,
        source_warehouse=warehouse,
    )
    assert item.acquired_cost == Decimal("120.00")
    assert item.origin == LoanerOrigin.OWN_STOCK
    assert item.barcode.startswith("3")
    assert StockMovement.objects.filter(
        lot=lot,
        kind=MovementKind.WRITE_OFF,
        quantity=Decimal("-1"),
    ).exists()


@pytest.mark.django_db
def test_pending_unique_constraint_on_item() -> None:
    user = UserFactory()
    item = LoanerItemFactory(state=LoanerItemState.AT_CLIENT)
    order = RepairOrderFactory()
    LoanerIssue.objects.create(
        order=order,
        item=item,
        issued_at=timezone.now(),
        issued_by=user,
        due_date=_due(),
        deposit_amount=Decimal("0.00"),
        resolution=LoanerResolution.PENDING,
    )
    with pytest.raises(IntegrityError):
        LoanerIssue.objects.create(
            order=RepairOrderFactory(),
            item=item,
            issued_at=timezone.now(),
            issued_by=user,
            due_date=_due(),
            deposit_amount=Decimal("0.00"),
            resolution=LoanerResolution.PENDING,
        )


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_temporary_loaner_return_then_issue_order() -> None:
    """Временная подмена: выдача → возврат залога → выдача заказа (docs/08-testing.md)."""
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    works_service.add_work(order=order, work_type=WorkTypeFactory(price="1000.00"), user=user)
    item = LoanerItemFactory()
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="2000.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_return(
        issue=issue,
        condition_on_return=LotCondition.USED,
        deposit_action=DepositAction.REFUND,
        user=user,
    )
    # Долг по работам закрываем оплатой, иначе BR-17.
    payments_service.pay_order(
        order=order,
        amount="1000.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=user,
    )
    updated = orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)
    assert updated.status == OrderStatus.ISSUED
    item.refresh_from_db()
    assert item.state == LoanerItemState.IN_FUND


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_exchange_end_to_end() -> None:
    """Обмен: выдача → обмен → зачёт → партия в обменном фонде (docs/08-testing.md)."""
    user = make_receptionist()
    exchange_fund_warehouse()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    item = LoanerItemFactory(exchange_price=Decimal("5500.00"))
    issue = issues_service.issue(
        order=order,
        item=item,
        deposit_amount="5500.00",
        due_date=_due(),
        user=user,
    )
    issues_service.resolve_exchange(issue=issue, user=user)
    money = order_selectors.order_money(order=order)
    assert money.total == Decimal("5500.00")
    assert money.debt == Decimal("0.00")
    updated = orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)
    assert updated.status == OrderStatus.ISSUED
    assert updated.closure_type == ClosureType.EXCHANGE


@pytest.mark.django_db
def test_repair_cost_rounded_once_on_post_and_void():
    user = UserFactory()
    item = LoanerItemFactory()
    repair = repairs_service.create_draft(item=item, user=user)
    repairs_service.add_work(repair=repair, work_type=WorkTypeFactory(price="0.01"), quantity="0.5")
    assert repairs_service.cost_total(repair=repair) == Decimal("0.01")
    repairs_service.post(repair=repair, user=user)
    item.refresh_from_db()
    assert item.invested_cost == Decimal("0.01")
    second = repairs_service.create_draft(item=item, user=user)
    with pytest.raises(BusinessRuleViolation) as err:
        repairs_service.void(repair=repair, user=user)
    assert err.value.code == "loaner_item_not_in_fund"
    repairs_service.delete_draft(repair=second)
    repairs_service.void(repair=repair, user=user)
    item.refresh_from_db()
    assert item.invested_cost == 0
