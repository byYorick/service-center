"""Назначает права на заказ-наряды слоя 06.

Идемпотентно: add() не дублирует. Не удаляет ранее выданные права (AR-22).
"""

from __future__ import annotations

from django.apps import apps as django_apps
from django.contrib.auth.management import create_permissions
from django.db import migrations


def _ensure_permissions() -> None:
    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None


def _add_perms(
    group, Permission, ContentType, specs: list[tuple[str, str, tuple[str, ...]]]
) -> None:
    for app_label, model, codenames in specs:
        ct = ContentType.objects.filter(app_label=app_label, model=model).first()
        if ct is None:
            continue
        for codename in codenames:
            perm = Permission.objects.filter(content_type=ct, codename=codename).first()
            if perm is not None:
                group.permissions.add(perm)


def assign_order_permissions(apps, schema_editor) -> None:
    _ensure_permissions()

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    for name in ("admin", "receptionist", "technician", "storekeeper"):
        Group.objects.get_or_create(name=name)

    # Чтение заказов и связанных сущностей — все роли (BR-40 режет queryset мастера).
    view_specs = [
        ("orders", "repairorder", ("view_repairorder",)),
        ("orders", "statuschange", ("view_statuschange",)),
        ("orders", "orderwork", ("view_orderwork",)),
        ("orders", "orderpart", ("view_orderpart",)),
    ]
    for name in ("admin", "receptionist", "technician", "storekeeper"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, view_specs)

    # Приём / правка / переходы — receptionist и admin.
    receptionist_specs = [
        (
            "orders",
            "repairorder",
            ("add_repairorder", "change_repairorder"),
        ),
        (
            "orders",
            "orderwork",
            ("add_orderwork", "change_orderwork", "delete_orderwork"),
        ),
        (
            "orders",
            "orderpart",
            ("add_orderpart", "change_orderpart", "delete_orderpart"),
        ),
        ("orders", "statuschange", ("add_statuschange",)),
    ]
    for name in ("admin", "receptionist"):
        _add_perms(Group.objects.get(name=name), Permission, ContentType, receptionist_specs)

    # Мастер: правка своих заказов, работы и запчасти (BR-40 — queryset).
    technician_specs = [
        ("orders", "repairorder", ("change_repairorder",)),
        (
            "orders",
            "orderwork",
            ("add_orderwork", "change_orderwork", "delete_orderwork"),
        ),
        (
            "orders",
            "orderpart",
            ("add_orderpart", "change_orderpart", "delete_orderpart"),
        ),
        ("orders", "statuschange", ("add_statuschange",)),
    ]
    _add_perms(Group.objects.get(name="technician"), Permission, ContentType, technician_specs)

    # Кладовщик: только запчасти в заказ.
    storekeeper_specs = [
        (
            "orders",
            "orderpart",
            ("add_orderpart", "change_orderpart", "delete_orderpart"),
        ),
    ]
    _add_perms(Group.objects.get(name="storekeeper"), Permission, ContentType, storekeeper_specs)

    # Admin: удаление заказа (на будущее; API удаления нет).
    admin_extra = [
        ("orders", "repairorder", ("delete_repairorder",)),
    ]
    _add_perms(Group.objects.get(name="admin"), Permission, ContentType, admin_extra)


def noop_reverse(apps, schema_editor) -> None:
    # Не снимаем права: могли быть выданы вручную (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_assign_warehouse_permissions"),
        ("orders", "0002_repair_orders"),
    ]

    operations = [
        migrations.RunPython(assign_order_permissions, noop_reverse),
    ]
