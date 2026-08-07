from decimal import Decimal

import factory
from django.utils import timezone

from apps.loaners.models import (
    LoanerIssue,
    LoanerItem,
    LoanerItemState,
    LoanerOrigin,
    LoanerResolution,
)
from apps.warehouse.models import LotCondition
from tests.factories.catalogs import PartFactory
from tests.factories.orders import RepairOrderFactory
from tests.factories.users import UserFactory


class LoanerItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = LoanerItem
        skip_postgeneration_save = True

    part = factory.SubFactory(PartFactory)
    inventory_no = factory.Sequence(lambda n: f"LF-{n:05d}")
    serial_number = ""
    condition = LotCondition.USED
    state = LoanerItemState.IN_FUND
    exchange_price = Decimal("5000.00")
    acquired_cost = Decimal("2000.00")
    invested_cost = Decimal("0.00")
    origin = LoanerOrigin.PURCHASE
    origin_order = None
    barcode = ""

    @factory.post_generation
    def assign_barcode(self, create, extracted, **kwargs):
        if not create:
            return
        if not self.barcode:
            self.barcode = f"3{self.pk:011d}"
            self.save(update_fields=["barcode", "updated_at"])


class LoanerIssueFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = LoanerIssue

    order = factory.SubFactory(RepairOrderFactory)
    item = factory.SubFactory(LoanerItemFactory)
    issued_at = factory.LazyFunction(timezone.now)
    issued_by = factory.SubFactory(UserFactory)
    due_date = factory.LazyFunction(timezone.localdate)
    deposit_amount = Decimal("3000.00")
    resolution = LoanerResolution.PENDING
    resolved_at = None
    resolved_by = None
    condition_on_return = ""
    comment = ""
