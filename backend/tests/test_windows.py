import importlib.util
import zipfile
from pathlib import Path

import pytest


@pytest.fixture
def installer():
    path = Path(__file__).resolve().parents[2] / "scripts" / "windows.py"
    spec = importlib.util.spec_from_file_location("windows_install", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reinstall_keeps_secrets_and_refuses_orphan_data(tmp_path, installer):
    keys = installer.credentials(tmp_path, True)
    assert installer.credentials(tmp_path, True) == keys
    assert keys["app"] != keys["owner"]
    (tmp_path / "settings.json").unlink()
    (tmp_path / "pgdata").mkdir()
    with pytest.raises(SystemExit, match="settings.json"):
        installer.credentials(tmp_path, True)


def test_cold_backup_keeps_media_and_all_database_directories(tmp_path, installer):
    cluster = tmp_path / "pgdata"
    (cluster / "pg_wal").mkdir(parents=True)
    (cluster / "PG_VERSION").write_bytes(b"16\n")
    (tmp_path / "settings.json").write_text("{}")
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "фото.png").write_bytes(b"sample")
    (cluster / "postmaster.pid").touch()
    with pytest.raises(SystemExit, match="работает"):
        installer.backup(tmp_path)
    (cluster / "postmaster.pid").unlink()
    installer.backup(tmp_path)
    with zipfile.ZipFile(next((tmp_path / "backups").glob("*.zip"))) as archive:
        assert archive.read("settings.json") == b"{}"
        assert archive.read("media/фото.png") == b"sample"
        assert archive.read("pgdata/PG_VERSION") == b"16\n"
        assert "pgdata/pg_wal/" in archive.namelist()


def test_windows_ui_routes_keep_private_files_and_api_separate(client, settings, tmp_path):
    settings.WINDOWS_DIST = tmp_path
    settings.ROOT_URLCONF = "config.windows_urls"
    (tmp_path / "index.html").write_bytes(b"Service Center")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "entry-a1.js").write_bytes(b"// ok")
    response = client.get("/orders/intake")
    assert b"".join(response.streaming_content) == b"Service Center"
    asset = client.get("/assets/entry-a1.js")
    assert asset["Content-Type"] == "text/javascript"
    assert b"".join(asset.streaming_content) == b"// ok"
    for path in ("/media/private/test", "/media/file", "/api/unknown", "/assets/missing.js"):
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("running", [False, True])
def test_stop_handles_ctrl_c_race(tmp_path, installer, monkeypatch, running):
    pid = tmp_path / "postmaster.pid"
    if running:
        pid.touch()
    calls = []

    def interrupted(*args, **kwargs):
        calls.append(args[-1])
        if args[-1] == "stop":
            pid.unlink()
            raise installer.subprocess.CalledProcessError(1, args)
        raise installer.subprocess.CalledProcessError(3, args)

    monkeypatch.setattr(installer, "pg_command", interrupted)
    installer.stop_postgres(tmp_path, tmp_path)
    assert calls == (["stop", "status"] if running else ["status"])


@pytest.mark.parametrize("status", [0, 1, 4])
def test_stop_reports_uncertain_or_failed_shutdown(tmp_path, installer, monkeypatch, status):
    def failed(*args, **kwargs):
        if status:
            raise installer.subprocess.CalledProcessError(status, args)

    monkeypatch.setattr(installer, "pg_command", failed)
    with pytest.raises(SystemExit, match="postgres.log"):
        installer.stop_postgres(tmp_path, tmp_path)
    if status:
        (tmp_path / "postmaster.pid").touch()
        with pytest.raises(SystemExit, match="postgres.log"):
            installer.stop_postgres(tmp_path, tmp_path)
        assert (tmp_path / "postmaster.pid").exists()
