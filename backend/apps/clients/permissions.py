from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.roles import ROLE_ADMIN
from apps.accounts.services.permissions import user_role
from apps.common.permissions import (
    CanDeactivateCatalogEntry,
    IsAuthenticatedReadOnlyOr,
    RolePermission,
)


class CanViewClient(RolePermission):
    """Список и карточка клиента — любой с view_client (все роли)."""

    message = "Недостаточно прав для просмотра клиентов."
    permission_codenames = ("clients.view_client",)


class CanViewWarehouse(RolePermission):
    message = "Недостаточно прав для просмотра складов."
    permission_codenames = ("clients.view_warehouse",)


class CanViewDevice(RolePermission):
    message = "Недостаточно прав для просмотра оборудования."
    permission_codenames = ("clients.view_device",)


class CanEditClient(IsAuthenticatedReadOnlyOr):
    """Создание/изменение клиентов — receptionist, admin."""

    permission_codenames = ("clients.change_client",)


class CanAddClient(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("clients.add_client",)


class CanDeactivateClient(CanDeactivateCatalogEntry):
    """Деактивация — change; жёсткое удаление — delete (admin)."""

    message = "Недостаточно прав для удаления клиента."
    permission_codenames = ("clients.change_client", "clients.delete_client")


class CanEditClientWarehouse(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("clients.change_warehouse",)


class CanAddClientWarehouse(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("clients.add_warehouse",)


class CanDeactivateWarehouse(CanDeactivateCatalogEntry):
    message = "Недостаточно прав для удаления склада."
    permission_codenames = ("clients.change_warehouse", "clients.delete_warehouse")


class CanEditDevice(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("clients.change_device",)


class CanAddDevice(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("clients.add_device",)


class CanDeactivateDevice(CanDeactivateCatalogEntry):
    message = "Недостаточно прав для удаления оборудования."
    permission_codenames = ("clients.change_device", "clients.delete_device")


class CanEditServiceWarehouse(BasePermission):
    """Правка складов сервиса (имя/адрес) — только admin."""

    message = "Склады сервиса может изменять только администратор."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return user_role(user) == ROLE_ADMIN or user.is_superuser
