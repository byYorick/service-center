"""Права на печатные формы PDF (слой 13, AR-16)."""

from __future__ import annotations

from typing import ClassVar

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.common.permissions import RolePermission
from apps.documents.models import DocumentType

# Тип документа → Django-права на объект-основание (контракт 13).
DOCUMENT_TYPE_PERMS: dict[str, tuple[str, ...]] = {
    DocumentType.ACCEPTANCE_RECEIPT: ("orders.view_repairorder",),
    DocumentType.ACCEPTANCE_ACT: ("orders.view_repairorder",),
    DocumentType.WORK_ACT: ("orders.view_repairorder",),
    DocumentType.TECHNICAL_CONCLUSION: ("orders.view_repairorder",),
    DocumentType.LOANER_ISSUE_ACT: ("loaners.view_loanerissue",),
    DocumentType.LOANER_RETURN_ACT: ("loaners.view_loanerissue",),
    DocumentType.EXCHANGE_ACT: ("loaners.view_loanerissue",),
    DocumentType.SALE_RECEIPT: ("trade.view_sale",),
    DocumentType.SALE_RETURN_WAYBILL: ("trade.view_salereturn",),
    DocumentType.CONSIGNMENT_USAGE_REPORT: ("warehouse.view_clientreceipt",),
    DocumentType.CLIENT_STOCK_RECONCILIATION: ("warehouse.view_inventory",),
    DocumentType.TEARDOWN_ACT: ("trade.view_teardown",),
}


def user_can_access_document_type(*, user, document_type: str) -> bool:
    """Роль допускает тип документа (без проверки конкретного объекта)."""
    if user is None or not user.is_authenticated:
        return False
    perms = DOCUMENT_TYPE_PERMS.get(document_type)
    if perms is None:
        return False
    return user.has_perms(perms)


class CanAccessDocumentType(BasePermission):
    """403, если аутентифицирован, но роль не допускает тип документа."""

    message = "Недостаточно прав для печати этого документа."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        document_type = getattr(view, "kwargs", {}).get("document_type")
        if document_type is None:
            return True
        if document_type not in DocumentType.values:
            # Неизвестный тип — view вернёт 400, не 403.
            return True
        return user_can_access_document_type(user=user, document_type=document_type)


class CanViewSuggestedDocument(RolePermission):
    """Подсказка типа документа при закрытии — любой аутентифицированный."""

    permission_codenames: ClassVar[tuple[str, ...]] = ()
