from .base import *  # noqa: F401, F403

DEBUG = True

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}


if env("TEST_DATABASE_URL", default=""):  # noqa: F405 — env объявлен в settings.base
    DATABASES["default"] = env.db("TEST_DATABASE_URL")  # noqa: F405 — env объявлен в settings.base
