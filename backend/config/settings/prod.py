from .base import *  # noqa: F401, F403
from .base import DATABASES as BASE_DATABASES
from .base import env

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
