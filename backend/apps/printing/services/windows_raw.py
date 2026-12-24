"""Передача TSPL в явно выбранную очередь Windows, без диалога и драйверного рендера."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes


class Document(ctypes.Structure):
    _fields_ = [
        ("name", wintypes.LPWSTR),
        ("output", wintypes.LPWSTR),
        ("datatype", wintypes.LPWSTR),
    ]


def write_job(spooler, queue: str, payload: bytes) -> None:
    def check(result):
        if not result:
            raise OSError("Ошибка службы печати Windows")
        return result

    handle = wintypes.HANDLE()
    check(spooler.OpenPrinterW(ctypes.c_wchar_p(queue), ctypes.byref(handle), None))
    try:
        document = Document("Сервисный центр", None, "RAW")
        check(spooler.StartDocPrinterW(handle, 1, ctypes.byref(document)))
        try:
            check(spooler.StartPagePrinter(handle))
            written = wintypes.DWORD()
            check(spooler.WritePrinter(handle, payload, len(payload), ctypes.byref(written)))
            if written.value != len(payload):
                raise OSError("Неполная запись задания")
            check(spooler.EndPagePrinter(handle))
            check(spooler.EndDocPrinter(handle))
        except OSError:
            spooler.AbortPrinter(handle)
            raise
    finally:
        spooler.ClosePrinter(handle)


if __name__ == "__main__":
    try:
        write_job(ctypes.WinDLL("winspool.drv"), sys.argv[1], sys.stdin.buffer.read())
    except OSError:
        sys.exit(1)
