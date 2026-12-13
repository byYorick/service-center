from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def scheduler(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("backup_scheduled")


def test_scheduled_backup_restarts_api_when_snapshot_fails(scheduler, tmp_path, monkeypatch):
    actions = []
    monkeypatch.setattr(scheduler, "api_running", lambda: True)
    monkeypatch.setattr(scheduler, "compose", lambda *args: actions.append(args))
    monkeypatch.setattr(scheduler, "wait_for_api", lambda url: actions.append(("health", url)))

    def fail(_root):
        raise OSError("Имитированный отказ диска")

    monkeypatch.setattr(scheduler, "create_backup", fail)
    with pytest.raises(OSError, match="отказ диска"):
        scheduler.scheduled(
            root=tmp_path, secondary=None, reserve=0, keep_days=30, health_url="http://test/"
        )
    assert actions == [("stop", "api"), ("start", "api"), ("health", "http://test/")]


def test_scheduled_backup_keeps_stopped_api_and_verifies_copy(scheduler, tmp_path, monkeypatch):
    staging = tmp_path / "source"
    secondary = tmp_path / "secondary"
    secondary.mkdir()
    original = staging / "full_20261213_065000_00000000000000000000000000000001"
    monkeypatch.setattr(scheduler, "api_running", lambda: False)

    def unexpected_call(*args):
        pytest.fail(f"API изначально остановлен: {args}")

    def create(_root):
        from json import dumps

        original.mkdir()
        (original / scheduler.DUMP).write_text("SQL")
        (original / scheduler.MEDIA).write_bytes(b"Media")
        (original / scheduler.MANIFEST).write_text(dumps(scheduler.manifest(original)))
        return original

    monkeypatch.setattr(scheduler, "compose", unexpected_call)
    monkeypatch.setattr(scheduler, "create_backup", create)
    bundle, copy = scheduler.scheduled(
        root=staging, secondary=secondary, reserve=0, keep_days=30, health_url="http://test/"
    )
    assert scheduler.verified(bundle)
    assert scheduler.verified(copy)
