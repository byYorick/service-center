"""Назначает группам права на справочники слоя 03.

Идемпотентно: add() не дублирует. Не удаляет ранее выданные права (AR-22).
"""

from __future__ import annotations

from django.apps import apps as django_apps
from django.contrib.auth.management import create_permissions
from django.db import migrations

# model_name → codenames for view (все роли)
CATALOG_VIEW = {
    ("clients", "client"): ("view_client",),
    ("clients", "warehouse"): ("view_warehouse",),
    ("clients", "device"): ("view_device",),
    ("warehouse", "partcategory"): ("view_partcategory",),
    ("warehouse", "part"): ("view_part",),
    ("orders", "worktype"): ("view_worktype",),
    ("trade", "supplier"): ("view_supplier",),
    ("common", "companysettings"): ("view_companysettings",),
}

# receptionist: клиенты, склады клиента, оборудование, виды работ
RECEPTIONIST_WRITE = {
    ("clients", "client"): ("add_client", "change_client"),
    ("clients", "warehouse"): ("add_warehouse", "change_warehouse"),
    ("clients", "device"): ("add_device", "change_device"),
    ("orders", "worktype"): ("add_worktype", "change_worktype"),
}

# storekeeper: номенклатура и поставщики
STOREKEEPER_WRITE = {
    ("warehouse", "partcategory"): ("add_partcategory", "change_partcategory"),
    ("warehouse", "part"): ("add_part", "change_part"),
    ("trade", "supplier"): ("add_supplier", "change_supplier"),
}

# admin: полный CRUD + настройки организации
ADMIN_WRITE = {
    ("clients", "client"): ("add_client", "change_client", "delete_client"),
    ("clients", "warehouse"): ("add_warehouse", "change_warehouse", "delete_warehouse"),
    ("clients", "device"): ("add_device", "change_device", "delete_device"),
    ("warehouse", "partcategory"): (
        "add_partcategory",
        "change_partcategory",
        "delete_partcategory",
    ),
    ("warehouse", "part"): ("add_part", "change_part", "delete_part"),
    ("orders", "worktype"): ("add_worktype", "change_worktype", "delete_worktype"),
    ("trade", "supplier"): ("add_supplier", "change_supplier", "delete_supplier"),
    ("common", "companysettings"): ("change_companysettings",),
}


def _ensure_permissions() -> None:
    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None


def _perms_for(Permission, ContentType, mapping: dict) -> list:
    result = []
    for (app_label, model), codenames in mapping.items():
        ct = ContentType.objects.filter(app_label=app_label, model=model).first()
        if ct is None:
            continue
        for codename in codenames:
            perm = Permission.objects.filter(content_type=ct, codename=codename).first()
            if perm is not None:
                result.append(perm)
    return result


def assign_catalog_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    view_perms = _perms_for(Permission, ContentType, CATALOG_VIEW)
    receptionist_write = _perms_for(Permission, ContentType, RECEPTIONIST_WRITE)
    storekeeper_write = _perms_for(Permission, ContentType, STOREKEEPER_WRITE)
    admin_write = _perms_for(Permission, ContentType, ADMIN_WRITE)

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        group = Group.objects.get(name=name)
        group.permissions.add(*view_perms)

    Group.objects.get(name="receptionist").permissions.add(*receptionist_write)
    Group.objects.get(name="storekeeper").permissions.add(*storekeeper_write)
    Group.objects.get(name="admin").permissions.add(*admin_write)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_create_role_groups"),
        ("clients", "0002_create_service_warehouses"),
        ("warehouse", "0001_catalogs_initial"),
        ("orders", "0001_catalogs_initial"),
        ("trade", "0001_catalogs_initial"),
        ("common", "0002_create_company_settings"),
    ]

    operations = [
        migrations.RunPython(assign_catalog_permissions, noop_reverse),
    ]
