from __future__ import annotations

from django.conf import settings

REFRESH_COOKIE_NAME = "refresh_token"


def set_refresh_cookie(response, refresh_token: str, *, secure: bool) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        httponly=True,
        samesite="Lax",
        secure=secure,
        path="/api/v1/auth/",
    )


def clear_refresh_cookie(response, *, secure: bool) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value="",
        max_age=0,
        httponly=True,
        samesite="Lax",
        secure=secure,
        path="/api/v1/auth/",
    )


def get_refresh_from_request(request) -> str | None:
    return request.COOKIES.get(REFRESH_COOKIE_NAME)
