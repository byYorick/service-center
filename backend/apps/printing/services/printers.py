"""Выбор очереди для одного рабочего места Windows. Данные хранятся вне Git."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings

from apps.common.exceptions import BusinessRuleViolation

# Выводим UTF-8 напрямую, независимо от кодовой страницы консоли Windows.
_LIST = r"""
$ErrorActionPreference = 'Stop'
$items = @(Get-Printer | Sort-Object Name | Select-Object Name, DriverName, PortName)
$json = ConvertTo-Json -InputObject $items -Compress
$bytes = [Text.Encoding]::UTF8.GetBytes($json)
[Console]::OpenStandardOutput().Write($bytes, 0, $bytes.Length)
"""
_MODEL = re.compile(r"(?<![a-z0-9])(?:gp[ -]*)?1224[ -]*t(?![a-z0-9])", re.I)
_LIST_ERROR = (
    "Не удалось получить принтеры Windows. Проверьте службу «Диспетчер печати» и обновите список."
)


def _path() -> Path | None:
    return getattr(settings, "LABEL_PRINTER_FILE", None)


def selected_queue() -> str:
    path = _path()
    if path:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, str) else ""
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            # При ошибке чтения нельзя незаметно переключиться на другую очередь.
            return ""
    return getattr(settings, "LABEL_PRINTER_QUEUE", "")


def _queues() -> list[dict]:
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    output = subprocess.run(
        [str(exe), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _LIST],
        capture_output=True,
        check=True,
        timeout=8,
    ).stdout
    items = json.loads(output)
    if not isinstance(items, list):
        raise ValueError
    queues = []
    for item in items:
        name, driver, port = item["Name"], item["DriverName"] or "", item["PortName"] or ""
        if not name:
            continue
        queues.append(
            {
                "name": name,
                "driver": driver,
                "port": port,
                "recommended": bool(_MODEL.search(name) or _MODEL.search(driver)),
            }
        )
    return queues


def configuration() -> dict:
    result = {
        "windows": _path() is not None,
        "queue": selected_queue(),
        "printers": [],
        "detail": "",
    }
    if result["windows"]:
        try:
            result["printers"] = _queues()
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError):
            result["detail"] = _LIST_ERROR
    return result


def save_queue(name: str) -> dict:
    path = _path()
    if not path:
        raise BusinessRuleViolation(
            "Выбор очереди доступен в Windows.", code="not_windows", rule=""
        )
    result = configuration()
    if name and result["detail"]:
        raise BusinessRuleViolation(
            _LIST_ERROR, code="printers_unavailable", rule="", status_code=503
        )
    if name and not any(printer["name"] == name for printer in result["printers"]):
        raise BusinessRuleViolation(
            "Принтер отсутствует в Windows. Обновите список и выберите очередь заново.",
            code="unknown_printer",
            rule="",
        )
    try:
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / path.name
            staged.write_text(json.dumps(name, ensure_ascii=False), encoding="utf-8")
            staged.replace(path)
    except OSError as error:
        raise BusinessRuleViolation(
            "Не удалось сохранить принтер. Проверьте доступ к папке данных.",
            code="printer_save_failed",
            rule="",
            status_code=503,
        ) from error
    result["queue"] = name
    return result
