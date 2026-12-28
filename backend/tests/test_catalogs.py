from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction
from django.db.utils import IntegrityError as DjangoIntegrityError

from apps.clients.models import ClientKind, Warehouse, WarehouseKind
from apps.clients.selectors import client_devices, search_clients
from apps.clients.services import clients as clients_service
from apps.clients.services import devices as devices_service
from apps.clients.services import warehouses as warehouses_service
from apps.common.exceptions import BusinessRuleViolation
from apps.common.phone import normalize_phone
from apps.warehouse.models import Part
from apps.warehouse.selectors import search_parts
from apps.warehouse.services import catalog as catalog_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    OrganizationFactory,
    PartFactory,
    WarehouseFactory,
)


@pytest.mark.django_db
def test_warehouse_client_constraint_requires_client_for_kind_client() -> None:
    with pytest.raises((IntegrityError, DjangoIntegrityError)), transaction.atomic():
        Warehouse.objects.create(
            kind=WarehouseKind.CLIENT,
            client=None,
            name="Без клиента",
            code="BAD",
        )


@pytest.mark.django_db
def test_warehouse_client_constraint_forbids_client_on_service_kind() -> None:
    client = ClientFactory()
    with pytest.raises((IntegrityError, DjangoIntegrityError)), transaction.atomic():
        Warehouse.objects.create(
            kind=WarehouseKind.SERVICE_MAIN,
            client=client,
            name="Неверный основной",
            code="BAD-MAIN",
        )


@pytest.mark.django_db
def test_create_client_warehouse_requires_client_in_service() -> None:
    with pytest.raises(BusinessRuleViolation) as exc:
        warehouses_service.create_warehouse(
            kind=WarehouseKind.CLIENT,
            name="Склад без клиента",
            client=None,
        )
    assert exc.value.code == "warehouse_client_required"


@pytest.mark.django_db
def test_part_article_unique_at_db() -> None:
    PartFactory(article="UNIQUE-1")
    with pytest.raises((IntegrityError, DjangoIntegrityError)), transaction.atomic():
        Part.objects.create(
            article="UNIQUE-1",
            name="Дубликат",
            unit="шт",
            sale_price="10.00",
            min_stock="0",
        )


@pytest.mark.django_db
def test_part_article_unique_in_service() -> None:
    catalog_service.create_part(article="ART-X", name="Первая", sale_price="10.00")
    with pytest.raises(BusinessRuleViolation) as exc:
        catalog_service.create_part(article="ART-X", name="Вторая", sale_price="20.00")
    assert exc.value.code == "article_taken"


@pytest.mark.django_db
def test_search_clients_by_name_fragment() -> None:
    ClientFactory(name="Иванов Пётр")
    ClientFactory(name="Сидоров Алексей")
    # SQLite LIKE NOCASE не сворачивает кириллицу; фрагмент в том же регистре.
    # В PostgreSQL icontains (ILIKE) находит и «иван».
    found = list(search_clients(query="Иван"))
    assert len(found) == 1
    assert found[0].name == "Иванов Пётр"


@pytest.mark.django_db
def test_search_clients_by_phone_fragment() -> None:
    clients_service.create_client(
        kind=ClientKind.PERSON,
        name="С телефоном",
        phone="8 (900) 111-22-33",
    )
    ClientFactory(name="Другой", phone="+79009998877")
    found = list(search_clients(query="900111"))
    assert len(found) == 1
    assert found[0].name == "С телефоном"
    assert found[0].phone == "+79001112233"


@pytest.mark.django_db
def test_search_clients_by_social_fragment() -> None:
    clients_service.create_client(
        kind=ClientKind.PERSON,
        name="С аккаунтом",
        social="@master_client",
    )
    ClientFactory(name="Другой", social="")
    found = list(search_clients(query="master_client"))
    assert len(found) == 1
    assert found[0].name == "С аккаунтом"
    assert found[0].social == "@master_client"


@pytest.mark.django_db
def test_search_clients_by_inn_fragment() -> None:
    OrganizationFactory(name="ООО Ромашка", inn="7701234567")
    found = list(search_clients(query="012345"))
    assert len(found) == 1
    assert found[0].inn == "7701234567"


@pytest.mark.django_db
def test_organization_requires_inn() -> None:
    with pytest.raises(BusinessRuleViolation) as exc:
        clients_service.create_client(
            kind=ClientKind.ORGANIZATION,
            name="ООО Без ИНН",
            inn="",
        )
    assert exc.value.code == "organization_inn_required"


@pytest.mark.django_db
def test_normalize_phone_variants() -> None:
    assert normalize_phone("8 (900) 123-45-67") == "+79001234567"
    assert normalize_phone("9001234567") == "+79001234567"
    assert normalize_phone("+7 900 123 45 67") == "+79001234567"
    assert normalize_phone("") == ""


@pytest.mark.django_db
def test_deactivate_client_excluded_from_default_search() -> None:
    active = clients_service.create_client(kind=ClientKind.PERSON, name="Активный")
    inactive = clients_service.create_client(kind=ClientKind.PERSON, name="Неактивный")
    clients_service.deactivate_client(client=inactive)

    default_ids = {c.pk for c in search_clients(query="")}
    assert active.pk in default_ids
    assert inactive.pk not in default_ids

    all_ids = {c.pk for c in search_clients(query="", include_inactive=True)}
    assert inactive.pk in all_ids


@pytest.mark.django_db
def test_deactivate_part_excluded_from_default_search() -> None:
    active = catalog_service.create_part(article="A-1", name="Активная")
    inactive = catalog_service.create_part(article="A-2", name="Неактивная")
    catalog_service.deactivate_part(part=inactive)

    default_ids = {p.pk for p in search_parts(query="")}
    assert active.pk in default_ids
    assert inactive.pk not in default_ids


@pytest.mark.django_db
def test_search_parts_by_article_and_name() -> None:
    PartFactory(article="MB-100", name="Материнская плата")
    PartFactory(article="HDD-200", name="Жёсткий диск")
    by_article = list(search_parts(query="MB-1"))
    assert len(by_article) == 1
    assert by_article[0].article == "MB-100"
    by_name = list(search_parts(query="диск"))
    assert len(by_name) == 1
    assert by_name[0].article == "HDD-200"


@pytest.mark.django_db
def test_client_devices_selector_and_site() -> None:
    client = ClientFactory()
    site = WarehouseFactory(client=client, name="Офис")
    device = devices_service.create_device(
        client=client,
        kind="МФУ",
        brand="HP",
        model="M428",
        serial_number="ABC123",
        site=site,
    )
    other = DeviceFactory(client=ClientFactory())

    devices = list(client_devices(client=client))
    assert [d.pk for d in devices] == [device.pk]
    assert other.pk not in {d.pk for d in devices}


@pytest.mark.django_db
def test_device_site_must_belong_to_client() -> None:
    client = ClientFactory()
    foreign_site = WarehouseFactory()
    with pytest.raises(BusinessRuleViolation) as exc:
        devices_service.create_device(
            client=client,
            kind="ПК",
            site=foreign_site,
        )
    assert exc.value.code == "device_site_mismatch"


@pytest.mark.django_db
def test_service_warehouses_created_by_migration() -> None:
    kinds = set(
        Warehouse.objects.exclude(kind=WarehouseKind.CLIENT).values_list("kind", flat=True),
    )
    assert kinds == {
        WarehouseKind.SERVICE_MAIN,
        WarehouseKind.LOANER_FUND,
        WarehouseKind.EXCHANGE_FUND,
        WarehouseKind.CONSIGNMENT_ZONE,
    }
