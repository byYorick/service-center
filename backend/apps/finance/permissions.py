from __future__ import annotations

from apps.common.permissions import RolePermission


class CanViewCash(RolePermission):
    """Журнал кассы и отчёт за смену — любой аутентифицированный."""

    message = "Недостаточно прав для просмотра кассы."
    permission_codenames = ()


class CanManualCash(RolePermission):
    """Прочий приход/расход — только admin (accounts.view_user)."""

    message = "Недостаточно прав для ручной кассовой операции."
    permission_codenames = ("accounts.view_user",)


class CanReverseCash(RolePermission):
    """Обратная проводка — admin (trade.void_document)."""

    message = "Недостаточно прав для отмены кассовой операции."
    permission_codenames = ("trade.void_document",)
