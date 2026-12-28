"""Имена ролей = имена Django-групп. Отдельного поля роли в User нет."""

from typing import Final

from django.db import models


class RoleName(models.TextChoices):
    ADMIN = "admin", "Администратор"
    RECEPTIONIST = "receptionist", "Приёмщик"
    TECHNICIAN = "technician", "Мастер"
    STOREKEEPER = "storekeeper", "Кладовщик"


ROLE_ADMIN: Final = RoleName.ADMIN
ROLE_RECEPTIONIST: Final = RoleName.RECEPTIONIST
ROLE_TECHNICIAN: Final = RoleName.TECHNICIAN
ROLE_STOREKEEPER: Final = RoleName.STOREKEEPER

REPAIR_ASSIGNEE_ROLES: Final = (ROLE_TECHNICIAN, ROLE_ADMIN)

ROLE_CHOICES: Final = RoleName.choices
ROLE_NAMES: Final[frozenset[str]] = frozenset(RoleName.values)

# При нескольких группах берём первую по приоритету.
ROLE_PRIORITY: Final[tuple[str, ...]] = (
    RoleName.ADMIN,
    RoleName.RECEPTIONIST,
    RoleName.TECHNICIAN,
    RoleName.STOREKEEPER,
)
