from decimal import Decimal

import factory
from django.utils import timezone

from apps.trade.models import Purchase, PurchaseItem, PurchaseStatus
from apps.warehouse.models import LotCondition
from tests.factories.catalogs import PartFactory, SupplierFactory
from tests.factories.users import UserFactory


class PurchaseFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Purchase

    supplier = factory.SubFactory(SupplierFactory)
    created_by = factory.SubFactory(UserFactory)
    date = factory.LazyFunction(timezone.localdate)
    document_number = ""
    comment = ""
    status = PurchaseStatus.DRAFT
    cash_transaction = None
    posted_at = None
    voided_at = None


class PurchaseItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PurchaseItem

    purchase = factory.SubFactory(PurchaseFactory)
    part = factory.SubFactory(PartFactory)
    condition = LotCondition.NEW
    quantity = Decimal("1")
    unit_cost = Decimal("100.00")
    sale_price = None
    reserved_for_order = None
    lot = None
