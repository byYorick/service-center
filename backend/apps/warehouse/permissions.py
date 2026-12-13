from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.common.permissions import RolePermission


class IsAuthenticatedReadOnlyOr(RolePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return super().has_permission(request, view)


class CanViewPartCategory(RolePermission):
    message = "Недостаточно прав для просмотра категорий."
    permission_codenames = ("warehouse.view_partcategory",)


class CanViewPart(RolePermission):
    message = "Недостаточно прав для просмотра номенклатуры."
    permission_codenames = ("warehouse.view_part",)


class CanViewStockLot(RolePermission):
    """Партии и остатки — view_stocklot (все роли)."""

    message = "Недостаточно прав для просмотра партий и остатков."
    permission_codenames = ("warehouse.view_stocklot",)


class CanEditPartCategory(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("warehouse.change_partcategory",)


class CanAddPartCategory(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("warehouse.add_partcategory",)


class CanDeactivatePartCategory(RolePermission):
    message = "Недостаточно прав для удаления категории."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return user.has_perm("warehouse.change_partcategory") or user.has_perm(
            "warehouse.delete_partcategory",
        )


class CanEditPart(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("warehouse.change_part",)


class CanAddPart(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("warehouse.add_part",)


class CanImportParts(RolePermission):
    message = "Недостаточно прав для импорта номенклатуры."
    permission_codenames = ("warehouse.view_part", "warehouse.add_part", "warehouse.change_part")


class CanDeactivatePart(RolePermission):
    message = "Недостаточно прав для удаления номенклатуры."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return user.has_perm("warehouse.change_part") or user.has_perm("warehouse.delete_part")


class CanOperateStock(RolePermission):
    """Перемещения, списания, FIFO-preview — кладовщик / admin."""

    message = "Недостаточно прав для складских операций."
    permission_codenames = ("warehouse.add_stockmovement",)


class CanViewInventory(RolePermission):
    message = "Недостаточно прав для просмотра инвентаризаций."
    permission_codenames = ("warehouse.view_inventory",)


class CanAddInventory(RolePermission):
    message = "Недостаточно прав для создания инвентаризации."
    permission_codenames = ("warehouse.add_inventory",)


class CanChangeInventory(RolePermission):
    message = "Недостаточно прав для изменения инвентаризации."
    permission_codenames = ("warehouse.change_inventory",)


def user_can_view_cost(user) -> bool:
    """BR-39: себестоимость только при праве view_cost."""
    if user is None or not user.is_authenticated:
        return False
    return user.has_perm("warehouse.view_cost")


class CanViewClientReceipt(RolePermission):
    message = "Недостаточно прав для просмотра приходов давальческих."
    permission_codenames = ("warehouse.view_clientreceipt",)


class CanAddClientReceipt(RolePermission):
    message = "Недостаточно прав для создания прихода давальческих."
    permission_codenames = ("warehouse.add_clientreceipt",)


class CanOperateConsignment(RolePermission):
    """Возврат давальческих — кладовщик / admin (движения склада)."""

    message = "Недостаточно прав для операций с давальческими."
    permission_codenames = ("warehouse.add_stockmovement",)


class CanTakeConsignmentForRepair(BasePermission):
    """Забор / снятие — storekeeper, admin, receptionist."""

    message = "Недостаточно прав для забора давальческих в ремонт."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return user.has_perm("warehouse.add_stockmovement") or user.has_perm(
            "orders.change_repairorder",
        )


class CanViewClientConsignmentReport(RolePermission):
    message = "Недостаточно прав для отчёта по давальческим."
    permission_codenames = ("warehouse.view_clientreceipt",)
