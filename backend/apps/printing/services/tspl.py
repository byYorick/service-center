"""Формирование TSPL и запись на устройство принтера этикеток."""

from __future__ import annotations

import logging
import math
import os
import select
import subprocess
import sys
import time
from pathlib import Path

from django.conf import settings
from PIL import Image

from apps.printing.services.labels import LABEL_LAYOUTS, PART_MEDIA, part_pixels
from apps.printing.services.printers import label_options, selected_queue

logger = logging.getLogger(__name__)

_STUB_DEVICES = frozenset({"/dev/null", ""})


def image_to_bitmap(image: Image.Image) -> tuple[int, int, bytes]:
    """
    Упаковка монохромного изображения для TSPL BITMAP.
    Бит 0 — чёрная точка; строка дополняется до целого числа байт.
    """
    mono = image.convert("1")
    width, height = mono.size
    pixels = mono.load()
    width_bytes = (width + 7) // 8
    data = bytearray(width_bytes * height)
    for y in range(height):
        row_offset = y * width_bytes
        for byte_i in range(width_bytes):
            value = 0
            for bit in range(8):
                x = byte_i * 8 + bit
                # Белая точка или padding за краем — бит 1; чёрная — 0.
                if x >= width or pixels[x, y] != 0:
                    value |= 0x80 >> bit
            data[row_offset + byte_i] = value
    return width_bytes, height, bytes(data)


def build(image: Image.Image, copies: int) -> bytes:
    """Последовательность TSPL: SIZE…BITMAP…PRINT."""
    if copies < 1:
        copies = 1
    width_mm, height_mm = next(
        (dims for key, dims in PART_MEDIA.items() if part_pixels(key) == image.size),
        (LABEL_LAYOUTS["width_mm"], LABEL_LAYOUTS["height_mm"]),
    )
    width_bytes, height, bitmap = image_to_bitmap(image)
    options = label_options()
    ribbon = {"printer": "", "direct": "SET RIBBON OFF\r\n", "transfer": "SET RIBBON ON\r\n"}[
        options["mode"]
    ]
    header = (
        f"SIZE {width_mm} mm, {height_mm} mm\r\n"
        f"GAP 2 mm, 0 mm\r\n"
        f"DIRECTION 1\r\n"
        f"{ribbon}"
        f"DENSITY {options['density']}\r\n"
        f"SPEED {options['speed']}\r\n"
        f"CLS\r\n"
        f"BITMAP 0,0,{width_bytes},{height},0,"
    ).encode("ascii")
    footer = f"\r\nPRINT {copies},1\r\n".encode("ascii")
    return header + bitmap + footer


def _device_path() -> str:
    return str(getattr(settings, "LABEL_PRINTER_DEVICE", "/dev/usb/lp0") or "")


def _timeout_sec() -> float:
    return float(getattr(settings, "LABEL_PRINTER_TIMEOUT", 5))


def device_available(path: str | None = None) -> bool:
    device = _device_path() if path is None else path
    if device in _STUB_DEVICES:
        return False
    return Path(device).exists()


def configured_device() -> str:
    return selected_queue() or ("" if _device_path() in _STUB_DEVICES else _device_path())


def printer_name() -> str:
    return configured_device() or "Не настроен"


def _send_windows(queue: str, payload: bytes, timeout: float) -> str | None:
    # Вызовы диспетчера печати могут блокироваться. Ограничиваем время отдельного процесса.
    try:
        subprocess.run(
            [sys.executable, "-I", str(Path(__file__).with_name("windows_raw.py")), queue],
            input=payload,
            timeout=timeout,
            check=True,
        )
    except subprocess.TimeoutExpired:
        return "Нет ответа от Windows. Перед повтором проверьте очередь принтера."
    except (OSError, subprocess.CalledProcessError):
        return f"Не удалось передать задание в очередь Windows «{queue}»."
    return None


def send(payload: bytes) -> str | None:
    """
    Запись в LABEL_PRINTER_DEVICE с таймаутом.
    Возвращает текст ошибки или None при успехе. Наружу не бросает (BR-42).
    """
    timeout = _timeout_sec()
    if timeout <= 0 or not math.isfinite(timeout):
        return "Некорректный таймаут записи на принтер этикеток"
    queue = selected_queue()
    if sys.platform == "win32":
        if queue:
            return _send_windows(queue, payload, timeout)
        return "Выберите и сохраните принтер этикеток в настройках печати."
    device = _device_path()
    if not device_available(device):
        reason = (
            "Принтер этикеток не подключён (устройство не настроено или недоступно)"
            if device in _STUB_DEVICES or not device
            else f"Устройство печати недоступно: {device}"
        )
        logger.info("label_printer_unavailable device=%s", device)
        return reason

    deadline = time.monotonic() + timeout
    try:
        fd = os.open(device, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as exc:
        logger.info("label_printer_open_failed device=%s err=%s", device, exc)
        return f"Не удалось открыть принтер: {exc}"

    try:
        poller = select.poll()
        poller.register(fd, select.POLLOUT)
        pending = memoryview(payload)
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not poller.poll(math.ceil(remaining * 1000)):
                return "Таймаут записи на принтер этикеток"
            try:
                written = os.write(fd, pending)
            except BlockingIOError:
                continue
            if written <= 0:
                return "Принтер этикеток закрыл соединение"
            pending = pending[written:]
    except OSError as exc:
        logger.info("label_printer_write_failed device=%s err=%s", device, exc)
        return f"Ошибка записи на принтер: {exc}"
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    return None


def gap_detect() -> str | None:
    return send(b"GAPDETECT\r\n")


def self_test() -> str | None:
    return send(b"SELFTEST\r\n")
