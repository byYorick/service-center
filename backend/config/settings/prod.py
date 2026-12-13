from .base import *  # noqa: F401, F403
from .base import env

DEBUG = False

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env.bool("HTTPS_ENABLED", default=False)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
