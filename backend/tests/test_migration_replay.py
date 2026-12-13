from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection

from apps.quality.models import TestTemplate as QualityTemplate
from apps.warehouse.models import MovementKind, StorageLocation
from apps.warehouse.services import stock
from apps.warehouse.services.storage_locations import create_location
from tests.factories import PartFactory, StockLotFactory, make_admin, service_main_warehouse

pytestmark = pytest.mark.django_db


def test_migration_stock_backfills_and_basic_template_idempotent():
    warehouse = service_main_warehouse()
    location = create_location(
        warehouse=warehouse, code="A-1", name="Полка", kind="cell", parent=None
    )
    part = PartFactory(article="OLD-123", sku="000123")
    movement = stock.receive(
        lot=StockLotFactory(part=part),
        warehouse=warehouse,
        location=location,
        kind=MovementKind.OPENING_IN,
        quantity="3",
        document_ref="opening:replay-test",
        user=make_admin(),
    )
    before = list(StorageLocation.objects.order_by("pk").values_list("pk", "barcode"))
    template = QualityTemplate.objects.get(code="basic", version=1)
    callbacks = [
        import_module("apps.warehouse.migrations.0006_component_catalog").backfill_sku,
        import_module("apps.warehouse.migrations.0007_storage_locations").backfill_locations,
        import_module("apps.quality.migrations.0002_seed_basic_template").seed_basic_template,
    ]
    with connection.cursor() as cursor:
        editor = SimpleNamespace(connection=connection, execute=cursor.execute)
        for _ in range(2):
            for callback in callbacks:
                callback(apps, editor)
    part.refresh_from_db()
    movement.refresh_from_db()
    assert part.sku == "000123"
    assert movement.location_id == location.pk and movement.quantity == 3
    assert list(StorageLocation.objects.order_by("pk").values_list("pk", "barcode")) == before
    assert QualityTemplate.objects.get(code="basic", version=1).pk == template.pk
