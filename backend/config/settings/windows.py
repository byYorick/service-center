"""Локальная установка на одном рабочем месте без обратного прокси."""

import os
from pathlib import Path

from .base import *  # noqa: F403
from .base import BASE_DIR

DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
ROOT_URLCONF = "config.windows_urls"
MEDIA_ROOT = Path(os.environ["SC_DATA"]) / "media"
WINDOWS_DIST = BASE_DIR.parent / "frontend" / "dist"
LABEL_PRINTER_DEVICE = "/dev/null"
