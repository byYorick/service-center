from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401, F403
from .base import ALLOWED_HOSTS, LOGGING, SECRET_KEY, env
from .base import DATABASES as BASE_DATABASES

DEBUG = False

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env.bool("HTTPS_ENABLED", default=False)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE
# Короткий пробный срок. Увеличить после проверки продления сертификата.
SECURE_HSTS_SECONDS = 300 if SESSION_COOKIE_SECURE else 0
SECURE_REFERRER_POLICY = "same-origin"

# Два синхронных процесса Gunicorn переиспользуют соединения между запросами.
DATABASES = {
    "default": {
        **BASE_DATABASES["default"],
        "CONN_MAX_AGE": env.int("DB_CONN_MAX_AGE", default=60),
        "CONN_HEALTH_CHECKS": True,
    }
}

# Имя сервера мастерской может быть внутренним. Мы не управляем его поддоменами
# и не регистрируем имя в списке предзагрузки HSTS публичных браузеров.
if SESSION_COOKIE_SECURE:
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    SECURE_HSTS_PRELOAD = False
    SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

if env.bool("SC_COMPOSE", default=False):
    if (
        len(SECRET_KEY) < 50
        or SECRET_KEY.startswith("django-insecure-")
        or len(set(SECRET_KEY)) < 5
    ):
        raise ImproperlyConfigured("Задайте случайный SECRET_KEY длиной от 50 символов.")
    if not ALLOWED_HOSTS or any(not h or h.startswith(".") or "*" in h for h in ALLOWED_HOSTS):
        raise ImproperlyConfigured("Перечислите точные имена сервера в ALLOWED_HOSTS.")

# В журналах Django не сохраняем путь запроса и содержимое исключений.
LOGGING["formatters"]["request_summary"] = {"()": "apps.common.security.RequestSummary"}
LOGGING["handlers"]["request_summary"] = {
    "class": "logging.StreamHandler",
    "formatter": "request_summary",
}
for logger_name in ("django.request", "django.security"):
    LOGGING["loggers"][logger_name] = {
        "handlers": ["request_summary"],
        "level": "WARNING",
        "propagate": False,
    }
