from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.roles import ROLE_ADMIN, ROLE_RECEPTIONIST, ROLE_STOREKEEPER, ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.common.permissions import RolePermission


class IsAuthenticatedReadOnlyOr(RolePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return super().has_permission(request, view)


class CanViewWorkType(RolePermission):
    message = "Недостаточно прав для просмотра видов работ."
    permission_codenames = ("orders.view_worktype",)


class CanViewOrder(RolePermission):
    """Список и карточка заказа — view_repairorder (BR-40 режет queryset мастера)."""

    message = "Недостаточно прав для просмотра заказ-нарядов."
    permission_codenames = ("orders.view_repairorder",)


class CanAddWorkType(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("orders.add_worktype",)


class CanEditWorkType(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("orders.change_worktype",)


class CanDeactivateWorkType(RolePermission):
    message = "Недостаточно прав для удаления вида работ."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return user.has_perm("orders.change_worktype") or user.has_perm("orders.delete_worktype")


class CanCreateOrder(RolePermission):
    """Приём оборудования — receptionist, admin."""

    message = "Недостаточно прав для создания заказ-наряда."
    permission_codenames = ("orders.add_repairorder",)


class CanUpdateOrder(RolePermission):
    """Правка карточки и переходы — receptionist, admin, technician (свои через queryset)."""

    message = "Недостаточно прав для изменения заказ-наряда."
    permission_codenames = ("orders.change_repairorder",)


class CanPayOrder(RolePermission):
    """Приём оплаты и возврат — receptionist, admin (контракт 08).

    Право change_repairorder есть и у мастера, поэтому дополнительно режем по роли.
    """

    message = "Недостаточно прав для приёма оплаты по заказу."
    permission_codenames = ("orders.change_repairorder",)

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not super().has_permission(request, view):
            return False
        return request.user.groups.filter(name__in=(ROLE_ADMIN, ROLE_RECEPTIONIST)).exists()


class CanAssignTechnician(RolePermission):
    """Назначение мастера — только receptionist / admin (право add)."""

    message = "Недостаточно прав для назначения мастера."
    permission_codenames = ("orders.add_repairorder",)


class CanWriteOrderWorks(RolePermission):
    message = "Недостаточно прав для изменения работ заказа."
    permission_codenames = ("orders.add_orderwork",)


class CanWriteOrderParts(RolePermission):
    message = "Недостаточно прав для изменения запчастей заказа."
    permission_codenames = ("orders.add_orderpart",)


class CanReserveForOrder(CanWriteOrderParts):
    message = "Недостаточно прав для резервирования запчастей в заказе."

    def has_permission(self, request: Request, view: APIView) -> bool:
        return super().has_permission(request, view) and (
            request.user.is_superuser
            or user_role(request.user)
            in (
                ROLE_ADMIN,
                ROLE_STOREKEEPER,
                ROLE_TECHNICIAN,
            )
        )
