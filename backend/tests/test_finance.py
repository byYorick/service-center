"""Тесты кассы и оплат: BR-17, BR-19, BR-28–BR-33, BR-49."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import (
    CashDirection,
    CashKind,
    CashTransaction,
    Payment,
    PaymentKind,
    PaymentMethod,
)
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.orders import selectors as order_selectors
from apps.orders.models import OrderStatus, RepairOrder
from apps.orders.services import orders as orders_service
from apps.orders.services import works as works_service
from apps.trade import selectors as sale_selectors
from apps.trade.services import sales as sales_service
from apps.trade.services.purchases import PurchaseItemInput, create_draft, post, void
from apps.warehouse.models import LotSource, MovementKind
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    UserFactory,
    WorkTypeFactory,
    make_admin,
    make_receptionist,
    service_main_warehouse,
)


def _grant_close_with_debt(user) -> None:
    ct = ContentType.objects.get_for_model(RepairOrder)
    perm = Permission.objects.get(content_type=ct, codename="close_order_with_debt")
    user.user_permissions.add(perm)


def _order_ready_with_work(*, price: str = "1000.00") -> tuple:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price=price),
        user=user,
    )
    return user, order


def _sale_draft_with_item(*, price: str = "100.00", quantity: str = "1") -> tuple:
    """Черновик продажи с одной позицией (остаток на складе уже есть)."""
    user = UserFactory()
    part = PartFactory(sale_price=price)
    lot = stock_service.create_lot(
        part=part,
        condition="new",
        unit_cost="10.00",
        source=LotSource.PURCHASE,
        source_ref="purchase:test",
        sale_price=price,
    )
    stock_service.receive(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=Decimal(quantity) + Decimal("5"),
        kind=MovementKind.PURCHASE_IN,
        document_ref=f"purchase:test:{lot.pk}",
        user=user,
        owner=None,
    )
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(
        sale=sale,
        lot=lot,
        quantity=Decimal(quantity),
        price=price,
    )
    return user, sale


@pytest.mark.django_db
def test_br30_pay_order_creates_exactly_one_cash_transaction() -> None:
    user, order = _order_ready_with_work()
    assert CashTransaction.objects.count() == 0

    payment = payments_service.pay_order(
        order=order,
        amount="400.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.ADVANCE,
        user=user,
    )

    assert Payment.objects.count() == 1
    assert CashTransaction.objects.count() == 1
    txn = payment.cash_transaction
    assert txn.kind == CashKind.REPAIR_REVENUE
    assert txn.direction == CashDirection.IN
    assert txn.amount == Decimal("400.00")
    assert txn.payment.pk == payment.pk


@pytest.mark.django_db
def test_br30_purchase_cash_has_no_payment() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=PartFactory(),
                condition="new",
                quantity="1",
                unit_cost="50.00",
            )
        ],
    )
    posted = post(purchase=purchase, user=user)
    assert posted.cash_transaction_id is not None
    assert not Payment.objects.filter(cash_transaction_id=posted.cash_transaction_id).exists()
    assert CashTransaction.objects.filter(kind=CashKind.PURCHASE_EXPENSE).count() == 1


@pytest.mark.django_db
def test_br31_overpay_rejected() -> None:
    user, order = _order_ready_with_work(price="100.00")
    payments_service.pay_order(
        order=order,
        amount="100.00",
        method=PaymentMethod.CARD,
        kind=PaymentKind.FINAL,
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        payments_service.pay_order(
            order=order,
            amount="0.01",
            method=PaymentMethod.CASH,
            kind=PaymentKind.FINAL,
            user=user,
        )

    assert exc.value.code == "order_overpay"
    assert exc.value.rule == "BR-31"
    assert Payment.objects.filter(order=order).count() == 1
    assert order_selectors.order_debt(order=order) == Decimal("0.00")


@pytest.mark.django_db
def test_br31_refund_reduces_paid_not_negative_payment() -> None:
    user, order = _order_ready_with_work(price="500.00")
    payments_service.pay_order(
        order=order,
        amount="500.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=user,
    )
    refund = payments_service.refund_order(
        order=order,
        amount="100.00",
        method=PaymentMethod.CASH,
        user=user,
        reason="переплата исправлена возвратом",
    )
    assert refund.kind == PaymentKind.REFUND
    assert refund.amount == Decimal("100.00")
    assert order_selectors.order_paid(order=order) == Decimal("400.00")
    assert order_selectors.order_debt(order=order) == Decimal("100.00")
    assert Payment.objects.filter(order=order, amount__lt=0).count() == 0


@pytest.mark.django_db
def test_br49_sale_overpay_rejected() -> None:
    user, sale = _sale_draft_with_item(price="100.00")
    assert sale_selectors.sale_totals(sale=sale).total == Decimal("100.00")

    payments_service.pay_sale(
        sale=sale,
        amount="100.00",
        method=PaymentMethod.CARD,
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        payments_service.pay_sale(
            sale=sale,
            amount="0.01",
            method=PaymentMethod.CASH,
            user=user,
        )

    assert exc.value.code == "sale_overpay"
    assert exc.value.rule == "BR-49"
    assert Payment.objects.filter(sale=sale, kind=PaymentKind.FINAL).count() == 1
    assert payments_service._sale_paid(sale=sale) == Decimal("100.00")


@pytest.mark.django_db
def test_br49_pay_sale_and_refund_ok() -> None:
    user, sale = _sale_draft_with_item(price="200.00")

    payment = payments_service.pay_sale(
        sale=sale,
        amount="200.00",
        method=PaymentMethod.CASH,
        user=user,
        kind=PaymentKind.FINAL,
    )
    assert payment.kind == PaymentKind.FINAL
    assert payment.amount == Decimal("200.00")
    assert payment.cash_transaction.kind == CashKind.SALE_REVENUE
    assert payment.cash_transaction.direction == CashDirection.IN
    assert payments_service._sale_paid(sale=sale) == Decimal("200.00")

    refund = payments_service.refund_sale(
        sale=sale,
        amount="50.00",
        method=PaymentMethod.CASH,
        user=user,
        reason="частичный возврат",
    )
    assert refund.kind == PaymentKind.REFUND
    assert refund.amount == Decimal("50.00")
    assert refund.cash_transaction.direction == CashDirection.OUT
    assert payments_service._sale_paid(sale=sale) == Decimal("150.00")
    assert Payment.objects.filter(sale=sale, amount__lt=0).count() == 0

    # После refund можно снова принять оплату до Sale.total (BR-49).
    top_up = payments_service.pay_sale(
        sale=sale,
        amount="50.00",
        method=PaymentMethod.CASH,
        user=user,
    )
    assert top_up.amount == Decimal("50.00")
    assert payments_service._sale_paid(sale=sale) == Decimal("200.00")


@pytest.mark.django_db
def test_br49_refund_exceeds_paid_rejected() -> None:
    user, sale = _sale_draft_with_item(price="80.00")
    payments_service.pay_sale(
        sale=sale,
        amount="80.00",
        method=PaymentMethod.CASH,
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        payments_service.refund_sale(
            sale=sale,
            amount="80.01",
            method=PaymentMethod.CASH,
            user=user,
        )

    assert exc.value.code == "refund_exceeds_paid"
    assert exc.value.rule == "BR-49"
    assert Payment.objects.filter(sale=sale, kind=PaymentKind.REFUND).count() == 0


@pytest.mark.django_db
def test_br19_debt_accounts_for_payments_and_deposit() -> None:
    user, order = _order_ready_with_work(price="1000.00")
    assert order_selectors.order_debt(order=order) == Decimal("1000.00")

    payments_service.pay_order(
        order=order,
        amount="300.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.ADVANCE,
        user=user,
    )
    assert order_selectors.order_paid(order=order) == Decimal("300.00")
    assert order_selectors.order_debt(order=order) == Decimal("700.00")

    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount="200.00",
        method=PaymentMethod.CASH,
        document_ref="loanerissue:1",
        user=user,
    )
    payments_service.apply_deposit(
        issue=SimpleNamespace(pk=1, deposit_amount=Decimal("200.00")),
        order=order,
        user=user,
    )
    money = order_selectors.order_money(order=order)
    assert money.paid == Decimal("300.00")
    assert money.deposit_applied == Decimal("200.00")
    assert money.debt == Decimal("500.00")


@pytest.mark.django_db
def test_br28_br29_deposits_not_in_revenue_but_in_balance() -> None:
    user = UserFactory()
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount="500.00",
        method=PaymentMethod.CASH,
        document_ref="loanerissue:9",
        user=user,
    )
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount="100.00",
        method=PaymentMethod.CARD,
        document_ref="order:1",
        user=user,
    )

    assert cash_service.revenue() == Decimal("100.00")
    assert cash_service.deposits_on_hand() == Decimal("500.00")
    assert cash_service.balance() == Decimal("600.00")

    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="500.00"),
        user=user,
    )
    payments_service.apply_deposit(
        issue=SimpleNamespace(pk=9, deposit_amount=Decimal("500.00")),
        order=order,
        user=user,
    )

    assert cash_service.revenue() == Decimal("100.00")
    assert cash_service.deposits_on_hand() == Decimal("0.00")
    # Физическая наличность не меняется при зачёте (BR-28).
    assert cash_service.balance() == Decimal("600.00")


@pytest.mark.django_db
def test_br17_issue_blocked_when_debt() -> None:
    user, order = _order_ready_with_work(price="250.00")
    assert order_selectors.order_debt(order=order) == Decimal("250.00")

    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)

    assert exc.value.code == "outstanding_debt"
    assert exc.value.rule == "BR-17"
    order.refresh_from_db()
    assert order.status == OrderStatus.READY
    assert order.issued_with_debt is False


@pytest.mark.django_db
def test_br17_admin_can_issue_with_debt_flag() -> None:
    admin = make_admin()
    _grant_close_with_debt(admin)
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="250.00"),
        user=admin,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.transition(
            order=order,
            to_status=OrderStatus.ISSUED,
            user=admin,
            issued_with_debt=True,
            comment=" ",
        )
    assert exc.value.code == "debt_issue_comment_required"
    order.refresh_from_db()
    assert order.status == OrderStatus.READY
    assert order.closed_at is None

    updated = orders_service.transition(
        order=order,
        to_status=OrderStatus.ISSUED,
        user=admin,
        issued_with_debt=True,
        comment="Клиент оплатит позже",
    )

    assert updated.status == OrderStatus.ISSUED
    assert updated.issued_with_debt is True
    assert updated.closed_at is not None


@pytest.mark.django_db
def test_br17_flag_without_permission_rejected() -> None:
    user, order = _order_ready_with_work(price="50.00")

    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.transition(
            order=order,
            to_status=OrderStatus.ISSUED,
            user=user,
            issued_with_debt=True,
        )

    assert exc.value.code == "outstanding_debt"
    order.refresh_from_db()
    assert order.status == OrderStatus.READY


@pytest.mark.django_db
def test_br32_purchase_posts_purchase_expense() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=PartFactory(),
                condition="new",
                quantity="2",
                unit_cost="75.25",
            )
        ],
    )
    posted = post(purchase=purchase, user=user)
    txn = CashTransaction.objects.get(pk=posted.cash_transaction_id)
    assert txn.kind == CashKind.PURCHASE_EXPENSE
    assert txn.direction == CashDirection.OUT
    assert txn.amount == Decimal("150.50")
    assert cash_service.balance() == Decimal("-150.50")


@pytest.mark.django_db
def test_br33_reverse_creates_opposite_keeps_original() -> None:
    user = UserFactory()
    original = cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.OTHER_IN,
        amount="80.00",
        method=PaymentMethod.CASH,
        document_ref="manual:1",
        user=user,
        comment="ошибка",
    )
    opposite = cash_service.reverse(
        transaction=original,
        user=user,
        reason="исправление",
    )

    assert CashTransaction.objects.count() == 2
    original.refresh_from_db()
    assert original.amount == Decimal("80.00")
    assert original.comment == "ошибка"
    assert opposite.reverses_id == original.pk
    assert opposite.direction == CashDirection.OUT
    assert opposite.kind == CashKind.OTHER_IN
    assert opposite.amount == Decimal("80.00")
    assert cash_service.balance() == Decimal("0.00")

    with pytest.raises(BusinessRuleViolation) as exc:
        cash_service.reverse(transaction=original, user=user)
    assert exc.value.code == "cash_already_reversed"
    # BR-33. База отклоняет второе сторно и при записи в обход сервиса.
    with pytest.raises(IntegrityError), transaction.atomic():
        opposite.pk = None
        opposite.save(force_insert=True)
    assert exc.value.rule == "BR-33"


@pytest.mark.django_db
def test_br33_purchase_void_reverses_cash() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=PartFactory(),
                condition="new",
                quantity="1",
                unit_cost="40.00",
            )
        ],
    )
    posted = post(purchase=purchase, user=user)
    original_id = posted.cash_transaction_id
    void(purchase=posted, user=user, reason="отмена")

    reverse_txn = CashTransaction.objects.get(reverses_id=original_id)
    assert reverse_txn.direction == CashDirection.IN
    assert reverse_txn.kind == CashKind.PURCHASE_EXPENSE
    assert cash_service.balance() == Decimal("0.00")


@pytest.mark.django_db
def test_shift_report_matches_journal() -> None:
    user = UserFactory()
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount="200.00",
        method=PaymentMethod.CASH,
        document_ref="order:1",
        user=user,
    )
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.SALE_REVENUE,
        amount="50.00",
        method=PaymentMethod.CARD,
        document_ref="sale:1",
        user=user,
    )
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount="300.00",
        method=PaymentMethod.CASH,
        document_ref="loanerissue:2",
        user=user,
    )
    cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.PURCHASE_EXPENSE,
        amount="70.00",
        method=PaymentMethod.CASH,
        document_ref="purchase:1",
        user=user,
    )

    report = cash_service.shift_report()
    assert report.revenue == Decimal("250.00")
    assert report.revenue_by_kind[CashKind.REPAIR_REVENUE] == Decimal("200.00")
    assert report.revenue_by_kind[CashKind.SALE_REVENUE] == Decimal("50.00")
    assert report.revenue_by_method[PaymentMethod.CASH] == Decimal("200.00")
    assert report.revenue_by_method[PaymentMethod.CARD] == Decimal("50.00")
    assert report.deposits_on_hand == Decimal("300.00")
    assert report.expenses == Decimal("70.00")
    assert report.balance == cash_service.balance()
    assert report.balance == Decimal("480.00")


@pytest.mark.django_db
def test_br47_other_in_out_in_balance_not_in_revenue() -> None:
    """BR-47 / BR-29: other_* входят в баланс кассы, но не в выручку смены."""
    user = UserFactory()
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount="100.00",
        method=PaymentMethod.CASH,
        document_ref="order:br47",
        user=user,
    )
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.OTHER_IN,
        amount="40.00",
        method=PaymentMethod.CASH,
        document_ref="manual:br47-in",
        user=user,
        comment="Нашёл в кассе",
    )
    cash_service.register(
        direction=CashDirection.OUT,
        kind=CashKind.OTHER_OUT,
        amount="15.00",
        method=PaymentMethod.CASH,
        document_ref="manual:br47-out",
        user=user,
        comment="Хознужды",
    )

    report = cash_service.shift_report()
    assert report.revenue == Decimal("100.00")
    assert report.other_in == Decimal("40.00")
    assert report.expenses == Decimal("15.00")
    assert cash_service.revenue() == Decimal("100.00")
    assert cash_service.balance() == Decimal("125.00")
    assert report.balance == Decimal("125.00")


@pytest.mark.django_db
def test_order_accepts_payment_of_rounded_total() -> None:
    from tests.factories.orders import OrderWorkFactory, RepairOrderFactory

    user = UserFactory()
    order = RepairOrderFactory()
    OrderWorkFactory(order=order, quantity=Decimal("0.500"), price=Decimal("0.01"))
    payment = payments_service.pay_order(
        order=order, amount="0.01", method=PaymentMethod.CASH, kind=PaymentKind.FINAL, user=user
    )
    assert payment.amount == Decimal("0.01")
    assert order_selectors.order_debt(order=order) == Decimal("0.00")


@pytest.mark.django_db
def test_reducing_paid_total_requires_refund():
    user, order = _order_ready_with_work(price="100")
    payments_service.pay_order(order=order, user=user, kind="advance", method="cash", amount="60")
    order = orders_service.update(order=order, user=user, discount="40")
    with pytest.raises(BusinessRuleViolation) as err:
        orders_service.update(order=order, user=user, discount="40.01")
    assert err.value.code == "order_overpay"
    with pytest.raises(BusinessRuleViolation) as err:
        works_service.remove_work(order_work=order.works.get(), user=user)
    assert err.value.code == "order_overpay"
    order.refresh_from_db()
    assert order.discount == Decimal("40") and order.works.count() == 1
    assert order_selectors.order_debt(order=order) == 0


@pytest.mark.django_db
def test_negative_order_balance_cannot_be_issued_with_admin_override():
    user = make_admin()
    order = RepairOrderFactory(status=OrderStatus.READY, discount="1.00")
    with pytest.raises(BusinessRuleViolation) as err:
        works_service.add_work(
            order=order,
            user=user,
            work_type=WorkTypeFactory(price="10"),
            quantity="0.5",
            discount="5.01",
        )
    assert err.value.code == "discount_exceeds_total"
    with pytest.raises(BusinessRuleViolation) as err:
        orders_service.transition(
            order=order,
            user=user,
            to_status="issued",
            issued_with_debt=True,
            comment="Проверка",
            preview_debt=Decimal("0"),
        )
    assert err.value.code == "negative_order_debt"
    assert not order.status_changes.exists()
