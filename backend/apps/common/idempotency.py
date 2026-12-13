import json
import re
from functools import wraps
from hashlib import sha256

from rest_framework.renderers import JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response

from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.request_replay import OperationResult, perform_once

_KEY = re.compile(r"[!-~]{1,128}")
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _digest(data: object) -> str:
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def _request_digest(request: Request) -> str:
    return _digest(
        (
            request.method,
            request.get_full_path(),
            request.content_type,
            sha256(request.body).hexdigest(),
        )
    )


def _access_digest(user) -> str:
    return _digest(
        (
            sorted(user.get_all_permissions()),
            sorted(user.groups.values_list("name", flat=True)),
            user.is_superuser,
        )
    )


def replayable(*, access: str | None = None):
    """Выполняется после проверки права на действие. Для replay повторяет проверку объекта."""

    def decorate(view):
        @wraps(view)
        def wrapped(self, request: Request, *args, **kwargs) -> Response:
            key = request.headers.get("Idempotency-Key")
            if key is None or request.method not in _WRITE_METHODS:
                return view(self, request, *args, **kwargs)
            if not _KEY.fullmatch(key):
                raise BusinessRuleViolation(
                    "Укажите от 1 до 128 печатных символов ASCII без пробелов.",
                    code="invalid_idempotency_key",
                    rule="",
                    fields={"Idempotency-Key": ["Некорректный ключ запроса"]},
                )

            def execute() -> OperationResult:
                response = view(self, request, *args, **kwargs)
                body = JSONRenderer().render(response.data)
                return OperationResult(
                    response.status_code,
                    json.loads(body) if body else None,
                    response.get("Location", ""),
                )

            def check_access() -> object:
                return getattr(self, access)() if access else None

            result = perform_once(
                user_id=request.user.pk,
                key_digest=sha256(key.encode()).hexdigest(),
                request_digest=_request_digest(request),
                access_digest=_access_digest(request.user),
                execute=execute,
                check_access=check_access,
            )
            headers = {"Location": result.location} if result.location else {}
            return Response(result.body, status=result.status_code, headers=headers)

        return wrapped

    return decorate
