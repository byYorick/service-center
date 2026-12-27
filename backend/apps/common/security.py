"""Журналируем только имя маршрута и служебные поля, без URL и тела запроса."""

import logging

audit = logging.getLogger("apps.security")


def security_headers(get_response):
    def middleware(request):
        response = get_response(request)
        if request.path_info.startswith(("/api/", "/media/")):
            response["Cache-Control"] = "private, no-store"
            record_event(request, response)
        return response

    return middleware


def record_event(request, response) -> None:
    route = getattr(request.resolver_match, "url_name", None)
    if not route or route == "health":
        return
    if (
        request.method in {"GET", "HEAD", "OPTIONS"}
        and response.status_code < 400
        and not response.has_header("Content-Disposition")
        and response.get("Content-Type", "").startswith("application/json")
    ):
        return
    actor = getattr(request, "security_actor", None) or getattr(
        getattr(request, "user", None), "pk", None
    )
    params = request.resolver_match.kwargs
    identifiers = {
        key: str(value)
        for key, value in params.items()
        if (key == "pk" or key.endswith(("_id", "_pk"))) and str(value).isdecimal()
    }
    data = getattr(response, "data", None)
    if isinstance(data, dict) and response.status_code < 300:
        if type(data.get("id")) is int:
            identifiers["result"] = data["id"]
        if route in {"user-detail", "user-list"} and data.get("role") in (
            "admin",
            "technician",
            "storekeeper",
            "receptionist",
        ):
            identifiers["role"] = data["role"]
            identifiers["active"] = bool(data.get("is_active"))
        if data.get("issued_with_debt") is True:
            identifiers["issued_with_debt"] = True
        if isinstance(data.get("succeeded"), list):
            identifiers["succeeded"] = [pk for pk in data["succeeded"] if type(pk) is int]
    audit.info(
        "event=%s method=%s actor=%s status=%d objects=%s",
        route,
        request.method if request.method in {"POST", "PUT", "PATCH", "DELETE", "GET"} else "other",
        actor or "-",
        response.status_code,
        identifiers,
    )


class RequestSummary(logging.Formatter):
    def format(self, record):
        status = getattr(record, "status_code", None)
        error = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else "-"
        return f"{self.formatTime(record)} {record.levelname} http={status} error={error}"
