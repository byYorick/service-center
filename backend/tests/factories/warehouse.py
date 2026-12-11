from decimal import Decimal

import factory
from django.utils import timezone

from apps.clients.models import Warehouse, WarehouseKind
from apps.warehouse.models import (
    Inventory,
    InventoryItem,
    InventoryStatus,
    LotCondition,
    LotSource,
    StockLot,
)
from apps.warehouse.services.storage_locations import system_location
from tests.factories.catalogs import PartFactory
from tests.factories.users import UserFactory


def service_main_warehouse() -> Warehouse:
    # После TransactionTestCase flush data-миграция не переигрывается.
    warehouse, _ = Warehouse.objects.get_or_create(
        kind=WarehouseKind.SERVICE_MAIN,
        defaults={
            "name": "Основной склад",
            "code": "MAIN",
            "address": "",
            "is_active": True,
            "client": None,
        },
    )
    return warehouse


def consignment_zone_warehouse() -> Warehouse:
    warehouse, _ = Warehouse.objects.get_or_create(
        kind=WarehouseKind.CONSIGNMENT_ZONE,
        defaults={
            "name": "Зона давальческих",
            "code": "CONSIGNMENT",
            "address": "",
            "is_active": True,
            "client": None,
        },
    )
    return warehouse


def exchange_fund_warehouse() -> Warehouse:
    warehouse, _ = Warehouse.objects.get_or_create(
        kind=WarehouseKind.EXCHANGE_FUND,
        defaults={
            "name": "Обменный фонд",
            "code": "EXCHANGE",
            "address": "",
            "is_active": True,
            "client": None,
        },
    )
    return warehouse


class StockLotFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = StockLot
        skip_postgeneration_save = True

    part = factory.SubFactory(PartFactory)
    condition = LotCondition.NEW
    unit_cost = Decimal("100.00")
    sale_price = None
    source = LotSource.PURCHASE
    source_ref = factory.Sequence(lambda n: f"purchase:{n}")
    barcode = ""
    received_at = factory.LazyFunction(timezone.now)
    note = ""

    @factory.post_generation
    def assign_barcode(self, create, extracted, **kwargs):
        if not create:
            return
        if not self.barcode:
            self.barcode = f"2{self.pk:011d}"
            self.save(update_fields=["barcode", "updated_at"])


class InventoryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Inventory

    warehouse = factory.LazyFunction(service_main_warehouse)
    created_by = factory.SubFactory(UserFactory)
    date = factory.LazyFunction(lambda: timezone.localdate())
    comment = ""
    status = InventoryStatus.DRAFT
    posted_at = None


class InventoryItemFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = InventoryItem

    inventory = factory.SubFactory(InventoryFactory)
    lot = factory.SubFactory(StockLotFactory)
    location = factory.LazyAttribute(lambda item: system_location(item.inventory.warehouse))
    owner = None
    expected_quantity = Decimal("0")
    actual_quantity = Decimal("0")
