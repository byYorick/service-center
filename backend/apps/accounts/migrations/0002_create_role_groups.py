"""Создаёт ролевые группы и назначает доступные сейчас права.

Кастомные права будущих моделей (view_cost, close_order_with_debt, void_document)
объявляются в Meta.permissions соответствующих моделей и назначаются группам
отдельными data-миграциями в своих слоях — TODO(слой 04+ / 06 / 15).
"""

from __future__ import annotations

from django.apps import apps as django_apps
from django.contrib.auth.management import create_permissions
from django.db import migrations

ROLE_GROUPS = (
    ("admin", "Администратор"),
    ("receptionist", "Приёмщик"),
    ("technician", "Мастер"),
    ("storekeeper", "Кладовщик"),
)

ADMIN_USER_PERMISSIONS = (
    "add_user",
    "change_user",
    "delete_user",
    "view_user",
)


def create_role_groups(apps, schema_editor) -> None:
    # Permissions появляются в post_migrate; в data-миграции создаём явно.
    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")

    user_ct = ContentType.objects.get(app_label="accounts", model="user")

    for name, _label in ROLE_GROUPS:
        Group.objects.get_or_create(name=name)

    admin_group = Group.objects.get(name="admin")
    for codename in ADMIN_USER_PERMISSIONS:
        perm = Permission.objects.filter(content_type=user_ct, codename=codename).first()
        if perm is not None:
            admin_group.permissions.add(perm)

    # TODO(слой 04): назначить storekeeper/admin право view_cost после появления модели.
    # TODO(слой 06): назначить admin право close_order_with_debt.
    # TODO(слой 05/09): назначить admin право void_document.


def noop_reverse(apps, schema_editor) -> None:
    # Не удаляем группы: могут быть привязаны пользователи (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(create_role_groups, noop_reverse),
    ]
