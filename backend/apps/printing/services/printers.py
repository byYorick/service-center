"""Выбор очереди для одного рабочего места Windows. Данные хранятся вне Git."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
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
_SAVE_LOCK = threading.Lock()
_LIST_ERROR = (
    "Не удалось получить принтеры Windows. Проверьте службу «Диспетчер печати» и обновите список."
)


def _path(*, documents: bool = False) -> Path | None:
    path = getattr(settings, "LABEL_PRINTER_FILE", None)
    return path.with_name("document-printer.json") if documents and path else path


MODES = ("printer", "direct", "transfer")
MIN_SPEED, MAX_SPEED = 2, 4
MIN_DENSITY, MAX_DENSITY = 0, 15
DEFAULT_OPTIONS = {"mode": "printer", "speed": 3, "density": 8}


def _valid_options(value: object) -> bool:
    return (
        isinstance(value, dict)
        and value.keys() == DEFAULT_OPTIONS.keys()
        and value["mode"] in MODES
        and type(value["speed"]) is int
        and MIN_SPEED <= value["speed"] <= MAX_SPEED
        and type(value["density"]) is int
        and MIN_DENSITY <= value["density"] <= MAX_DENSITY
    )


def _read(*, documents: bool = False) -> tuple[str, dict]:
    path = _path(documents=documents)
    if path:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, str):
                return value, DEFAULT_OPTIONS.copy()
            if (
                not documents
                and isinstance(value, dict)
                and isinstance(value.get("queue"), str)
                and _valid_options(value.get("options"))
            ):
                return value["queue"], value["options"]
            return "", DEFAULT_OPTIONS.copy()
        except FileNotFoundError:
            pass
        except (ValueError, OSError):
            # При ошибке чтения нельзя незаметно переключиться на другую очередь.
            return "", DEFAULT_OPTIONS.copy()
    return (
        "" if documents else getattr(settings, "LABEL_PRINTER_QUEUE", "")
    ), DEFAULT_OPTIONS.copy()


def selected_queue(*, documents: bool = False) -> str:
    return _read(documents=documents)[0]


def label_options() -> dict:
    return _read()[1]


def powershell() -> str:
    return str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")


def _queues() -> list[dict]:
    output = subprocess.run(
        [powershell(), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _LIST],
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
        label = bool(_MODEL.search(name) or _MODEL.search(driver))
        virtual = port.upper() in {"FILE:", "PORTPROMPT:", "NUL:", "FAX:"} or driver.lower() in {
            "microsoft print to pdf",
            "microsoft xps document writer",
            "microsoft xps document writer v4",
        }
        queues.append(
            {
                "name": name,
                "driver": driver,
                "port": port,
                "recommended": label,
                "documents": not label and not virtual,
            }
        )
    return queues


def configuration() -> dict:
    queue, options = _read()
    result = {
        "options": options,
        "windows": _path() is not None,
        "queue": queue,
        "document_queue": selected_queue(documents=True),
        "printers": [],
        "detail": "",
    }
    if result["windows"]:
        try:
            result["printers"] = _queues()
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError):
            result["detail"] = _LIST_ERROR
    return result


def save_queue(name: str, *, documents: bool = False, options: dict | None = None) -> dict:
    with _SAVE_LOCK:
        return _save_queue(name, documents=documents, options=options)


def _save_queue(name: str, *, documents: bool, options: dict | None) -> dict:
    path = _path(documents=documents)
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
    other = result["queue" if documents else "document_queue"]
    if name and (
        name.casefold() == other.casefold()
        or (documents and not any(q["name"] == name and q["documents"] for q in result["printers"]))
    ):
        raise BusinessRuleViolation(
            "Выберите отдельный принтер для документов и отдельный для этикеток.",
            code="incompatible_printer",
            rule="",
        )
    value: str | dict = name
    if not documents:
        if options is not None:
            if not _valid_options(options):
                raise BusinessRuleViolation(
                    "Проверьте параметры этикеток.", code="invalid_options", rule=""
                )
            result["options"] = options
        if result["options"] != DEFAULT_OPTIONS:
            value = {"queue": name, "options": result["options"]}
    try:
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / path.name
            staged.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            staged.replace(path)
    except OSError as error:
        raise BusinessRuleViolation(
            "Не удалось сохранить принтер. Проверьте доступ к папке данных.",
            code="printer_save_failed",
            rule="",
            status_code=503,
        ) from error
    result["document_queue" if documents else "queue"] = name
    return result
