"""Локальная установка на одном рабочем месте без обратного прокси."""

import os
from pathlib import Path

from .base import *  # noqa: F403
from .base import BASE_DIR, OCR_TESSERACT_BIN

DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
ROOT_URLCONF = "config.windows_urls"
MEDIA_ROOT = Path(os.environ["SC_DATA"]) / "media"
WINDOWS_DIST = BASE_DIR.parent / "frontend" / "dist"
LABEL_PRINTER_DEVICE = "/dev/null"

if not OCR_TESSERACT_BIN and os.name == "nt":
    for root in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        executable = Path(os.environ.get(root, "")) / "Tesseract-OCR" / "tesseract.exe"
        if executable.is_absolute() and executable.is_file():
            OCR_TESSERACT_BIN = str(executable)
            break

# Только явное имя очереди, чтобы не отправлять TSPL на обычный принтер по умолчанию.
LABEL_PRINTER_QUEUE = os.environ.get("SC_LABEL_PRINTER", "").strip()
LABEL_PRINTER_FILE = Path(os.environ["SC_DATA"]) / "label-printer.json"
