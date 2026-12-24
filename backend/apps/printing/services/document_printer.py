"""Печать только сформированных сервером PDF в сохранённой очереди Windows."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from apps.common.exceptions import BusinessRuleViolation
from apps.printing.services.printers import powershell, selected_queue


def _spool(queue: str, pdf: bytes) -> None:
    script = Path(__file__).with_name("print_document.ps1").read_text(encoding="utf-8")
    # PDF идёт через stdin. Имя очереди не подставляется в код PowerShell.
    subprocess.run(
        [powershell(), "-NoProfile", "-NonInteractive", "-Command", script + "\nSend-Document"],
        env={**os.environ, "SC_DOCUMENT_QUEUE": queue},
        input=pdf,
        capture_output=True,
        check=True,
        timeout=90,
    )


def print_pdf(*, pdf: bytes, expected_queue: str) -> dict:
    queue = selected_queue(documents=True)
    if not queue or queue.casefold() == selected_queue().casefold():
        raise BusinessRuleViolation(
            "Выберите основной принтер для документов в настройках печати.",
            code="document_printer_missing",
            rule="",
            status_code=409,
        )
    if expected_queue != queue:
        raise BusinessRuleViolation(
            "Основной принтер изменился. Обновите страницу и проверьте выбор перед печатью.",
            code="document_printer_changed",
            rule="",
            status_code=409,
        )
    try:
        _spool(queue, pdf)
    except subprocess.TimeoutExpired:
        detail = "Принтер не ответил вовремя. Проверьте очередь Windows перед повтором."
    except (KeyError, OSError, subprocess.CalledProcessError):
        detail = (
            f"Не удалось передать документ в «{queue}». "
            "Проверьте принтер и очередь Windows. Можно открыть PDF."
        )
    else:
        return {"device": queue, "ok": True}
    return {"device": queue, "ok": False, "detail": detail}
