from decimal import Decimal

import factory
from django.utils import timezone

from apps.trade.models import Teardown, TeardownItem, TeardownStatus
from tests.factories.catalogs import PartFactory
from tests.factories.users import UserFactory
from tests.factories.warehouse import StockLotFactory


class TeardownFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Teardown

    created_by = factory.SubFactory(UserFactory)
    date = factory.LazyFunction(timezone.localdate)
    comment = ""
    source_lot = factory.SubFactory(StockLotFactory)
    source_loaner_item = None
    source_cost = Decimal("100.00")
    status = TeardownStatus.DRAFT
    posted_at = None
    voided_at = None


class TeardownItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TeardownItem

    teardown = factory.SubFactory(TeardownFactory)
    part = factory.SubFactory(PartFactory)
    quantity = Decimal("1")
    estimated_value = Decimal("50.00")
    allocated_cost = None
    lot = None
