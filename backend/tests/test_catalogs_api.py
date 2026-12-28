from __future__ import annotations

import pytest
from django.contrib.auth.models import Group, Permission
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.clients.models import ClientKind, WarehouseKind
from apps.common.services import company_settings as company_settings_service
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartCategoryFactory,
    WarehouseFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
)


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _grant_catalog_perms() -> None:
    """Выдаёт права как в data-миграции 0003 (на случай чистой тестовой БД без миграции)."""
    from django.apps import apps as django_apps
    from django.contrib.auth.management import create_permissions

    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None

    def add_perms(group_name: str, specs: list[tuple[str, str, list[str]]]) -> None:
        group, _ = Group.objects.get_or_create(name=group_name)
        for app_label, model, codenames in specs:
            perms = Permission.objects.filter(
                content_type__app_label=app_label,
                content_type__model=model,
                codename__in=codenames,
            )
            group.permissions.add(*perms)

    view_specs = [
        ("clients", "client", ["view_client"]),
        ("clients", "warehouse", ["view_warehouse"]),
        ("clients", "device", ["view_device"]),
        ("warehouse", "partcategory", ["view_partcategory"]),
        ("warehouse", "part", ["view_part"]),
        ("orders", "worktype", ["view_worktype"]),
        ("trade", "supplier", ["view_supplier"]),
        ("common", "companysettings", ["view_companysettings"]),
    ]
    for role in ("admin", "receptionist", "technician", "storekeeper"):
        add_perms(role, view_specs)

    add_perms(
        "receptionist",
        [
            ("clients", "client", ["add_client", "change_client"]),
            ("clients", "warehouse", ["add_warehouse", "change_warehouse"]),
            ("clients", "device", ["add_device", "change_device"]),
            ("orders", "worktype", ["add_worktype", "change_worktype"]),
        ],
    )
    add_perms(
        "storekeeper",
        [
            ("warehouse", "partcategory", ["add_partcategory", "change_partcategory"]),
            ("warehouse", "part", ["add_part", "change_part"]),
            ("trade", "supplier", ["add_supplier", "change_supplier"]),
        ],
    )
    add_perms(
        "admin",
        [
            ("clients", "client", ["add_client", "change_client", "delete_client"]),
            ("clients", "warehouse", ["add_warehouse", "change_warehouse", "delete_warehouse"]),
            ("clients", "device", ["add_device", "change_device", "delete_device"]),
            (
                "warehouse",
                "partcategory",
                ["add_partcategory", "change_partcategory", "delete_partcategory"],
            ),
            ("warehouse", "part", ["add_part", "change_part", "delete_part"]),
            ("orders", "worktype", ["add_worktype", "change_worktype", "delete_worktype"]),
            ("trade", "supplier", ["add_supplier", "change_supplier", "delete_supplier"]),
            ("common", "companysettings", ["change_companysettings"]),
        ],
    )


@pytest.fixture
def catalog_perms(db):
    _grant_catalog_perms()


@pytest.mark.django_db
def test_clients_list_requires_auth(api: APIClient) -> None:
    response = api.get("/api/v1/clients/")
    assert response.status_code == 401


@pytest.mark.django_db
def test_clients_crud_receptionist(api: APIClient, catalog_perms) -> None:
    user = make_receptionist(username="rec-cat", password="secret123")
    headers = _auth(user)

    created = api.post(
        "/api/v1/clients/",
        {
            "kind": ClientKind.PERSON,
            "name": "Иванов",
            "phone": "8 (900) 111-22-33",
            "social": " @ivanov_sc ",
            "skip_approval": True,
        },
        format="json",
        **headers,
    )
    assert created.status_code == 201
    assert created.data["phone"] == "+79001112233"
    assert created.data["social"] == "@ivanov_sc"
    assert created.data["skip_approval"] is True
    client_id = created.data["id"]

    listed = api.get("/api/v1/clients/", **headers)
    assert listed.status_code == 200
    assert listed.data["count"] >= 1

    patched = api.patch(
        f"/api/v1/clients/{client_id}/",
        {"note": "VIP"},
        format="json",
        **headers,
    )
    assert patched.status_code == 200
    assert patched.data["note"] == "VIP"

    deleted = api.delete(f"/api/v1/clients/{client_id}/", **headers)
    assert deleted.status_code == 204

    detail = api.get(f"/api/v1/clients/{client_id}/", **headers)
    assert detail.status_code == 404  # деактивирован и скрыт по умолчанию

    with_inactive = api.get(
        f"/api/v1/clients/{client_id}/",
        {"include_inactive": "true"},
        **headers,
    )
    # include_inactive на retrieve не применяется через filter — object get_object без фильтра
    # После soft delete объект существует, retrieve должен вернуть его.
    # Но get_queryset фильтрует is_active=True, поэтому 404. Это ожидаемо для non-admin.
    assert with_inactive.status_code in (403, 404)


@pytest.mark.django_db
def test_organization_inn_required_via_api(api: APIClient, catalog_perms) -> None:
    user = make_receptionist(username="rec-org", password="secret123")
    response = api.post(
        "/api/v1/clients/",
        {"kind": ClientKind.ORGANIZATION, "name": "ООО Без ИНН"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "organization_inn_required"


@pytest.mark.django_db
def test_technician_cannot_create_client(api: APIClient, catalog_perms) -> None:
    user = make_technician(username="tech-cat", password="secret123")
    response = api.post(
        "/api/v1/clients/",
        {"kind": ClientKind.PERSON, "name": "Нет прав"},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_include_inactive_forbidden_for_receptionist(api: APIClient, catalog_perms) -> None:
    ClientFactory(name="Активный")
    ClientFactory(name="Неактивный", is_active=False)
    user = make_receptionist(username="rec-inactive", password="secret123")
    response = api.get(
        "/api/v1/clients/",
        {"include_inactive": "true"},
        **_auth(user),
    )
    assert response.status_code == 403
    assert response.data["code"] == "permission_denied"


@pytest.mark.django_db
def test_admin_include_inactive(api: APIClient, catalog_perms) -> None:
    ClientFactory(name="Активный")
    ClientFactory(name="Неактивный", is_active=False)
    user = make_admin(username="admin-inactive", password="secret123")
    response = api.get(
        "/api/v1/clients/",
        {"include_inactive": "true"},
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["count"] >= 2


@pytest.mark.django_db
def test_client_warehouses_and_devices_nested(api: APIClient, catalog_perms) -> None:
    user = make_receptionist(username="rec-nested", password="secret123")
    headers = _auth(user)
    client = ClientFactory()

    wh = api.post(
        f"/api/v1/clients/{client.pk}/warehouses/",
        {"name": "Объект 1", "code": "OBJ1"},
        format="json",
        **headers,
    )
    assert wh.status_code == 201
    assert wh.data["kind"] == WarehouseKind.CLIENT
    assert wh.data["client_id"] == client.pk
    warehouse_id = wh.data["id"]

    device = api.post(
        f"/api/v1/clients/{client.pk}/devices/",
        {
            "kind": "Ноутбук",
            "brand": "Lenovo",
            "serial_number": "SN-API-1",
            "site_id": warehouse_id,
        },
        format="json",
        **headers,
    )
    assert device.status_code == 201
    assert device.data["site_id"] == warehouse_id
    assert device.data["client_id"] == client.pk


@pytest.mark.django_db
def test_device_changes_respect_client_and_site(api: APIClient, catalog_perms) -> None:
    headers = _auth(make_receptionist(username="rec-device", password="secret123"))
    site = WarehouseFactory()
    device = DeviceFactory(client=site.client, site=site)
    wrong = f"/api/v1/clients/{ClientFactory().pk}/devices/{device.pk}/"
    nested = f"/api/v1/clients/{device.client_id}/devices/{device.pk}/"
    direct = f"/api/v1/devices/{device.pk}/"

    assert api.patch(wrong, {"note": "Чужой"}, format="json", **headers).status_code == 404
    assert api.delete(wrong, **headers).status_code == 404
    device.refresh_from_db()
    assert device.is_active and not device.note

    updated = api.patch(nested, {"note": "Проверено"}, format="json", **headers)
    assert updated.status_code == 200
    assert updated.data["site_id"] == site.pk
    cleared = api.patch(direct, {"site_id": None}, format="json", **headers)
    assert cleared.status_code == 200
    assert cleared.data["site_id"] is None
    assert cleared.data["note"] == "Проверено"
    assert api.delete(nested, **headers).status_code == 204
    device.refresh_from_db()
    assert not device.is_active
    assert api.get(direct, **headers).status_code == 404


@pytest.mark.django_db
def test_device_site_mismatch_via_api(api: APIClient, catalog_perms) -> None:
    user = make_receptionist(username="rec-site", password="secret123")
    client = ClientFactory()
    other_wh = WarehouseFactory()  # другой клиент
    response = api.post(
        f"/api/v1/clients/{client.pk}/devices/",
        {"kind": "ПК", "site_id": other_wh.pk},
        format="json",
        **_auth(user),
    )
    assert response.status_code == 400
    assert response.data["code"] == "device_site_mismatch"


@pytest.mark.django_db
def test_parts_storekeeper_and_article_taken(api: APIClient, catalog_perms) -> None:
    user = make_storekeeper(username="store-parts", password="secret123")
    headers = _auth(user)
    category = PartCategoryFactory()

    created = api.post(
        "/api/v1/parts/",
        {
            "article": "API-ART-1",
            "name": "Винт",
            "category_id": category.pk,
            "sale_price": "12.50",
            "min_stock": "1.000",
        },
        format="json",
        **headers,
    )
    assert created.status_code == 201
    assert created.data["sale_price"] == "12.50"
    assert created.data["category_name"] == category.name

    dup = api.post(
        "/api/v1/parts/",
        {"article": "API-ART-1", "name": "Дубль"},
        format="json",
        **headers,
    )
    assert dup.status_code == 400
    assert dup.data["code"] == "article_taken"

    tech = make_technician(username="tech-parts", password="secret123")
    denied = api.post(
        "/api/v1/parts/",
        {"article": "X", "name": "Нет"},
        format="json",
        **_auth(tech),
    )
    assert denied.status_code == 403


@pytest.mark.django_db
def test_work_types_and_suppliers(api: APIClient, catalog_perms) -> None:
    receptionist = make_receptionist(username="rec-wt", password="secret123")
    storekeeper = make_storekeeper(username="store-sup", password="secret123")

    def create_work():
        return api.post(
            "/api/v1/work-types/",
            {"name": "Диагностика", "price": "800.00", "default_duration": 30},
            format="json",
            HTTP_IDEMPOTENCY_KEY="create-work",
            **_auth(receptionist),
        )

    wt = create_work()
    assert wt.status_code == 201
    assert create_work().data["id"] == wt.data["id"]
    assert wt.data["price"] == "800.00"

    sup = api.post(
        "/api/v1/suppliers/",
        {"name": "Поставщик API", "phone": "9002223344"},
        format="json",
        **_auth(storekeeper),
    )
    assert sup.status_code == 201
    assert str(sup.data["phone"]).startswith("+7")


@pytest.mark.django_db
def test_company_settings_singleton(api: APIClient, catalog_perms) -> None:
    company_settings_service.get_company_settings()
    tech = make_technician(username="tech-cs", password="secret123")
    admin = make_admin(username="admin-cs", password="secret123")

    read = api.get("/api/v1/company-settings/", **_auth(tech))
    assert read.status_code == 200
    assert "name" in read.data

    denied = api.patch(
        "/api/v1/company-settings/",
        {"name": "Новое имя"},
        format="json",
        **_auth(tech),
    )
    assert denied.status_code == 403

    updated = api.patch(
        "/api/v1/company-settings/",
        {"name": "Сервис Центр Тест", "phone": "8 900 555-66-77"},
        format="json",
        **_auth(admin),
    )
    assert updated.status_code == 200
    assert updated.data["name"] == "Сервис Центр Тест"
    assert updated.data["phone"] == "+79005556677"


@pytest.mark.django_db
def test_warehouses_list_and_service_patch_admin_only(api: APIClient, catalog_perms) -> None:
    from apps.clients.models import Warehouse

    service_wh = Warehouse.objects.filter(kind=WarehouseKind.SERVICE_MAIN).first()
    if service_wh is None:
        service_wh = Warehouse.objects.create(
            kind=WarehouseKind.SERVICE_MAIN,
            name="Основной",
            code="MAIN",
        )

    receptionist = make_receptionist(username="rec-wh", password="secret123")
    admin = make_admin(username="admin-wh", password="secret123")

    listed = api.get("/api/v1/warehouses/", **_auth(receptionist))
    assert listed.status_code == 200

    denied = api.patch(
        f"/api/v1/warehouses/{service_wh.pk}/",
        {"name": "Переименован"},
        format="json",
        **_auth(receptionist),
    )
    assert denied.status_code == 403

    ok = api.patch(
        f"/api/v1/warehouses/{service_wh.pk}/",
        {"name": "Основной склад"},
        format="json",
        **_auth(admin),
    )
    assert ok.status_code == 200
    assert ok.data["name"] == "Основной склад"


@pytest.mark.django_db
def test_admin_hard_delete_client(api: APIClient, catalog_perms) -> None:
    admin = make_admin(username="admin-del", password="secret123")
    client = ClientFactory()
    response = api.delete(f"/api/v1/clients/{client.pk}/", **_auth(admin))
    assert response.status_code == 204
    from apps.clients.models import Client

    assert not Client.objects.filter(pk=client.pk).exists()


@pytest.mark.django_db
def test_schema_contains_catalog_paths(api: APIClient) -> None:
    response = api.get("/api/schema/")
    assert response.status_code == 200
    body = response.content.decode()
    for path in (
        "/api/v1/clients/",
        "/api/v1/parts/",
        "/api/v1/work-types/",
        "/api/v1/suppliers/",
        "/api/v1/company-settings/",
        "/api/v1/part-categories/",
        "/api/v1/devices/",
        "/api/v1/warehouses/",
    ):
        assert path in body


@pytest.mark.django_db
def test_supplier_contacts_and_matches(api: APIClient, catalog_perms) -> None:
    base = "/api/v1/suppliers/"
    url = base + "matches/"
    assert api.post(url, {"name": "Детали"}, format="json").status_code == 401
    api.force_authenticate(make_storekeeper())
    payload = {
        "name": "Радио Shop",
        "phone": "+7 (900) 123-45-67",
        "contact_person": "Иван",
        "website": "https://shop.example.org",
        "note": "Склад №1",
    }
    created = api.post(base, payload, format="json")
    assert created.status_code == 201
    assert created.data["website"] == payload["website"]
    assert created.data["phone"] == "+79001234567"
    pk = created.data["id"]
    for website in ("ftp://shop.example.org", "javascript:alert(1)", "нет"):
        assert api.post(base, {**payload, "website": website}, format="json").status_code == 400
    assert api.post(base, {"name": "Другой"}, format="json").status_code == 201
    assert (
        api.post(base, {"name": "Радио Shop", "is_active": False}, format="json").status_code == 201
    )

    def matches(**params):
        response = api.post(url, params, format="json")
        assert response.status_code == 200
        return [r["id"] for r in response.data]

    assert matches(name="  Радио SHOP ") == [pk]
    assert matches(name="Магазин", phone="8 900 1234567") == [pk]
    assert matches(name="Магазин", phone="") == []
    assert matches(name=payload["name"], phone=payload["phone"], exclude_id=pk) == []
    duplicate = api.post(base, payload, format="json")
    assert duplicate.status_code == 201
    assert matches(name=payload["name"], phone=payload["phone"]) == [pk, duplicate.data["id"]]
    detail = f"{base}{pk}/"
    assert (
        api.patch(detail, {"note": "Доставка"}, format="json").data["website"] == payload["website"]
    )
    assert api.patch(detail, {"website": ""}, format="json").data["website"] == ""


@pytest.mark.django_db
def test_intake_contact_and_serial_matches_with_replay(api, catalog_perms):
    from apps.equipment.models import EquipmentModel, EquipmentRevision

    api.force_authenticate(make_receptionist())
    payload = {"name": "Иван Петров", "kind": "person", "phone": "8 (900) 123-45-67"}
    url = "/api/v1/clients/"

    def save(path, data, key):
        result = api.post(path, data, format="json", HTTP_IDEMPOTENCY_KEY=key)
        assert result.status_code == 201, result.data
        return result.data["id"]

    client = save(url, payload, "client")
    assert save(url, payload, "client") == client
    second = ClientFactory(email="contacts@example.com")
    assert api.get(url, {"search": "8 900 123-45-67"}).data["results"][0]["id"] == client
    rows = api.get(url, {"match_phone": "9001234567", "match_email": "Contacts@example.com"}).data
    assert {row["id"] for row in rows["results"]} == {client, second.pk}
    path = f"{url}{client}/devices/"
    data = {"kind": "Блок питания", "serial_number": "TEST-05", "model": "Маркировка"}
    device = save(path, data, "device")
    assert save(path, data, "device") == device
    assert api.get(path, {"serial_number": "test-05"}).data["count"] == 1
    model = EquipmentModel.objects.create(name="A", manufacturer="M", kind="БП")
    revision = EquipmentRevision.objects.create(equipment_model=model, code="A1")
    api.force_authenticate(make_admin())
    updated = api.patch(
        f"{path}{device}/",
        {"equipment_model": model.pk, "equipment_revision": revision.pk},
        format="json",
    )
    assert updated.status_code == 200, updated.data
    assert updated.data["model"] == "Маркировка"
    assert updated.data["equipment_revision"] == revision.pk


@pytest.mark.django_db
def test_company_invalid_contact_and_period(api, catalog_perms):
    admin = make_admin()
    for field, value in (("phone", "нет"), ("default_warranty_days", 99999999)):
        result = api.patch(
            "/api/v1/company-settings/", {field: value}, format="json", **_auth(admin)
        )
        assert result.status_code == 400
        assert result.data["code"] == "validation_error"
        assert field in result.data["fields"]
