from __future__ import annotations

import logging
from typing import Any

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("apps.business")


class BusinessRuleViolation(Exception):
    """Business-rule failure mapped to the API error format (docs/05)."""

    def __init__(
        self,
        detail: str,
        *,
        code: str,
        rule: str,
        fields: dict[str, list[str]] | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.rule = rule
        self.fields = fields or {}
        self.status_code = status_code


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, BusinessRuleViolation):
        # CS-08: ожидаемый отказ, не exception-stack (слой 15).
        logger.info(
            "business_rule_refusal code=%s rule=%s detail=%s",
            exc.code,
            exc.rule,
            exc.detail,
        )
        return Response(
            {
                "detail": exc.detail,
                "code": exc.code,
                "rule": exc.rule,
                "fields": exc.fields,
            },
            status=exc.status_code,
        )

    response = exception_handler(exc, context)
    if response is None:
        return None

    # Normalize DRF validation / auth errors toward the shared envelope.
    data = response.data
    if isinstance(data, dict) and "detail" in data and "code" not in data:
        detail = data["detail"]
        code = getattr(detail, "code", None) or "error"
        response.data = {
            "detail": str(detail),
            "code": code,
            "rule": "",
            "fields": {},
        }
    elif isinstance(data, dict) and "detail" not in data:
        response.data = {
            "detail": "Ошибка валидации.",
            "code": "validation_error",
            "rule": "",
            "fields": data,
        }
    elif isinstance(data, list):
        response.data = {
            "detail": "; ".join(str(item) for item in data),
            "code": "error",
            "rule": "",
            "fields": {},
        }

    return response
