"""Параметры серверного принтера. Путь задаётся только при развёртывании."""

from django.conf import settings

from apps.printing.models import LabelPrinterSettings

MODES = ("printer", "direct", "transfer")
MIN_SPEED, MAX_SPEED = 2, 4
MIN_DENSITY, MAX_DENSITY = 0, 15
DEFAULT_OPTIONS = {"mode": "printer", "speed": 3, "density": 8}


def configured_device() -> str:
    path = settings.LABEL_PRINTER_DEVICE
    return "" if path == "/dev/null" else path or ""


def label_options() -> dict:
    return (
        LabelPrinterSettings.objects.filter(pk=1).values("mode", "speed", "density").first()
        or DEFAULT_OPTIONS.copy()
    )


def configuration() -> dict:
    return {"device": configured_device(), "options": label_options()}


def save_options(options: dict) -> dict:
    LabelPrinterSettings.objects.update_or_create(pk=1, defaults=options)
    return configuration()
