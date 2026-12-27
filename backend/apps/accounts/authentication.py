from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken, Token


class SessionRefreshToken(RefreshToken):
    @property
    def access_token(self) -> AccessToken:
        token = super().access_token
        token["sid"] = self[api_settings.JTI_CLAIM]
        token["exp"] = min(token["exp"], self["exp"])
        return token


class SessionAuthentication(JWTAuthentication):
    def get_user(self, validated_token: Token):
        user = super().get_user(validated_token)
        # Авторизация каждой операции учитывает выход и отзыв сессии на другом устройстве.
        if not OutstandingToken.objects.filter(
            user=user, jti=validated_token.get("sid"), blacklistedtoken__isnull=True
        ).exists():
            raise AuthenticationFailed("Сеанс завершён.", code="session_revoked")
        return user


class SessionScheme(SimpleJWTScheme):
    target_class = SessionAuthentication
