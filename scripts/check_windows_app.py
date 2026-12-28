"""Проверка локальной установки Windows и восстановления на одноразовых данных."""

import ctypes
import json
import os
import re
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener
from zipfile import ZipFile

import windows


def check_app(url, password):
    client = build_opener(ProxyHandler({}))
    with client.open(url + "orders/issue", timeout=15) as response:
        asset = re.search(r'src="(/assets/[^"]+\.js)"', response.read().decode())
        assert asset
    with client.open(url.rstrip("/") + asset[1], timeout=15) as response:
        assert response.headers.get_content_type() == "text/javascript"
        assert response.read()
    login = Request(
        url + "api/v1/auth/login/",
        data=json.dumps({"username": "admin", "password": password}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with client.open(login, timeout=15) as response:
        token = json.load(response)["access"]
    me = Request(url + "api/v1/auth/me/", headers={"Authorization": f"Bearer {token}"})
    with client.open(me, timeout=15) as response:
        assert json.load(response)["username"] == "admin"
    raise KeyboardInterrupt  # Штатная остановка через Ctrl+C после проверки сервера.


def run(action):
    with patch.object(sys, "argv", ["windows.py", action]):
        windows.main()


def main():
    password = secrets.token_urlsafe(32)
    with TemporaryDirectory(dir=os.getenv("RUNNER_TEMP")) as tmp, patch.dict(os.environ):
        data = Path(tmp) / "Service Center"
        data.mkdir()
        os.environ["SC_DATA"] = str(data)
        os.environ.pop("SC_NO_BROWSER", None)
        windows.prepare_postgres(data)
        binaries = data / "pgsql" / "bin"
        for name in ("vcruntime140.dll", "msvcp140.dll"):
            ctypes.WinDLL(name)
        for name in ("libintl-9.dll", "icuuc67.dll", "libpq.dll"):
            ctypes.WinDLL(str(binaries / name))
        windows.pg_command(binaries, "initdb", "--version")
        windows.pg_command(binaries, "postgres", "--version")
        with patch("getpass.getpass", return_value=password):
            run("install")
        (data / "media" / "фото.txt").write_bytes(b"test")
        with patch("webbrowser.open", side_effect=lambda url: check_app(url, password)) as opened:
            run("start")
            opened.assert_called_once()
            assert not (data / "pgdata" / "postmaster.pid").exists()
            run("backup")
            restored = Path(tmp) / "Restored"
            with ZipFile(next((data / "backups").glob("*.zip"))) as archive:
                archive.extractall(restored)
            assert (restored / "media" / "фото.txt").read_bytes() == b"test"
            os.environ["PG_BIN"] = str(data / "pgsql" / "bin")
            os.environ["SC_DATA"] = str(restored)
            opened.reset_mock()
            run("start")
            opened.assert_called_once()
            assert not (restored / "pgdata" / "postmaster.pid").exists()


if __name__ == "__main__":
    main()
