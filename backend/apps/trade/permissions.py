from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS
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


class CanViewSupplier(RolePermission):
    message = "Недостаточно прав для просмотра поставщиков."
    permission_codenames = ("trade.view_supplier",)


class CanAddSupplier(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("trade.add_supplier",)


class CanEditSupplier(IsAuthenticatedReadOnlyOr):
    permission_codenames = ("trade.change_supplier",)


class CanDeactivateSupplier(RolePermission):
    message = "Недостаточно прав для удаления поставщика."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return user.has_perm("trade.change_supplier") or user.has_perm("trade.delete_supplier")


class CanViewPurchase(RolePermission):
    message = "Недостаточно прав для просмотра закупок."
    permission_codenames = ("trade.view_purchase",)


class CanAddPurchase(RolePermission):
    message = "Недостаточно прав для создания закупки."
    permission_codenames = ("trade.add_purchase",)


class CanChangePurchase(RolePermission):
    message = "Недостаточно прав для изменения закупки."
    permission_codenames = ("trade.change_purchase",)


class CanDeletePurchase(RolePermission):
    """Удаление черновика закупки — только admin (BR-41)."""

    message = "Недостаточно прав для удаления закупки."
    permission_codenames = ("trade.delete_purchase",)


class CanVoidPurchase(RolePermission):
    """Отмена проведённого документа — только admin (void_document)."""

    message = "Недостаточно прав для отмены проведённой закупки."
    permission_codenames = ("trade.void_document",)


class CanViewSale(RolePermission):
    message = "Недостаточно прав для просмотра продаж."
    permission_codenames = ("trade.view_sale",)


class CanAddSale(RolePermission):
    message = "Недостаточно прав для создания продажи."
    permission_codenames = ("trade.add_sale",)


class CanChangeSale(RolePermission):
    message = "Недостаточно прав для изменения продажи."
    permission_codenames = ("trade.change_sale",)


class CanDeleteSale(RolePermission):
    """Удаление черновика продажи — только admin (BR-41)."""

    message = "Недостаточно прав для удаления продажи."
    permission_codenames = ("trade.delete_sale",)


class CanVoidSale(RolePermission):
    """Отмена проведённой продажи — только admin (void_document)."""

    message = "Недостаточно прав для отмены проведённой продажи."
    permission_codenames = ("trade.void_document",)


class CanAddSaleReturn(RolePermission):
    message = "Недостаточно прав для оформления возврата продажи."
    permission_codenames = ("trade.add_salereturn",)


class CanViewTeardown(RolePermission):
    message = "Недостаточно прав для просмотра разборок."
    permission_codenames = ("trade.view_teardown",)


class CanAddTeardown(RolePermission):
    message = "Недостаточно прав для создания разборки."
    permission_codenames = ("trade.add_teardown",)


class CanChangeTeardown(RolePermission):
    message = "Недостаточно прав для изменения разборки."
    permission_codenames = ("trade.change_teardown",)


class CanDeleteTeardown(RolePermission):
    """Удаление черновика разборки — только admin (BR-41)."""

    message = "Недостаточно прав для удаления разборки."
    permission_codenames = ("trade.delete_teardown",)


class CanVoidTeardown(RolePermission):
    """Отмена проведённой разборки — только admin (void_document)."""

    message = "Недостаточно прав для отмены проведённой разборки."
    permission_codenames = ("trade.void_document",)


class CanViewProcurement(RolePermission):
    message = "Недостаточно прав для просмотра снабжения."
    permission_codenames = ("trade.view_purchase", "warehouse.view_cost")
