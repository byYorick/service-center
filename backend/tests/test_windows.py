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
