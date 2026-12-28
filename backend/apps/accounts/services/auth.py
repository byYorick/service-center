from __future__ import annotations

from dataclasses import dataclass

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.utils import get_md5_hash_password

from apps.accounts.authentication import SessionRefreshToken
from apps.accounts.models import User
from apps.common.exceptions import BusinessRuleViolation


@dataclass(frozen=True, slots=True)
class AuthTokens:
    access: str
    refresh: str
    user_id: int


def login(*, username: str, password: str) -> AuthTokens:
    """Проверяет учётные данные и выдаёт пару JWT."""
    try:
        user = User.objects.get(username=username)
    except User.DoesNotExist as exc:
        User().set_password(password)
        raise BusinessRuleViolation(
            "Неверный логин или пароль",
            code="invalid_credentials",
            rule="",
            status_code=401,
        ) from exc

    if not user.check_password(password):
        raise BusinessRuleViolation(
            "Неверный логин или пароль",
            code="invalid_credentials",
            rule="",
            status_code=401,
        )

    if not user.is_active:
        raise BusinessRuleViolation(
            "Учётная запись отключена",
            code="user_inactive",
            rule="",
            status_code=401,
        )

    refresh = SessionRefreshToken.for_user(user)
    return AuthTokens(access=str(refresh.access_token), refresh=str(refresh), user_id=user.pk)


def refresh_access(*, refresh_token: str) -> AuthTokens:
    try:
        refresh = SessionRefreshToken(refresh_token)
        user_id = refresh.get(api_settings.USER_ID_CLAIM)
        user = User.objects.filter(**{api_settings.USER_ID_FIELD: user_id}, is_active=True).first()
        if user is None or refresh.get(api_settings.REVOKE_TOKEN_CLAIM) != get_md5_hash_password(
            user.password
        ):
            raise TokenError("Inactive or missing user")
    except TokenError as exc:
        raise BusinessRuleViolation(
            "Токен обновления недействителен или истёк",
            code="invalid_refresh",
            rule="",
            status_code=401,
        ) from exc
    access = str(refresh.access_token)
    return AuthTokens(access=access, refresh=str(refresh), user_id=user.pk)


def logout(*, refresh_token: str) -> None:
    try:
        token = SessionRefreshToken(refresh_token)
        token.blacklist()
    except TokenError:
        # Просроченный или уже отозванный токен не мешает браузеру удалить cookie.
        return


def end_session(*, user_id: int, session_id: str) -> None:
    session = OutstandingToken.objects.filter(user_id=user_id, jti=session_id).first()
    if session:
        BlacklistedToken.objects.get_or_create(token=session)
