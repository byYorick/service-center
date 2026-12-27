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


def test_missing_mount_keeps_local_copy_and_reports_failure(scheduler, tmp_path, monkeypatch):
    from json import dumps

    secondary = tmp_path / "secondary"
    secondary.mkdir()
    bundle = tmp_path / "full_20261213_065000_00000000000000000000000000000001"
    bundle.mkdir()
    (bundle / scheduler.DUMP).write_text("SQL")
    (bundle / scheduler.MEDIA).write_bytes(b"Media")
    (bundle / scheduler.MANIFEST).write_text(dumps(scheduler.manifest(bundle)))
    monkeypatch.setattr(scheduler, "api_running", lambda: False)
    monkeypatch.setattr(scheduler, "create_backup", lambda root: bundle)
    monkeypatch.setenv("BACKUP_REQUIRE_MOUNT", "1")
    with pytest.raises(ValueError, match="Локальная копия готова"):
        scheduler.scheduled(
            root=tmp_path, secondary=secondary, reserve=0, keep_days=30, health_url="http://test/"
        )
    assert scheduler.verified(bundle)
    assert (bundle / scheduler.STAMP).is_file()
    assert not list(secondary.iterdir())


def test_monitor_detects_missing_stale_and_corrupt_backups(scheduler, tmp_path, monkeypatch):
    import json
    import os

    monitor = import_module("monitor")
    with pytest.raises(ValueError, match="Нет плановой"):
        monitor.newest(tmp_path, deep=False)
    bundle = tmp_path / "full_20261213_065000_00000000000000000000000000000001"
    bundle.mkdir()
    (bundle / scheduler.DUMP).write_text("SQL")
    (bundle / scheduler.MEDIA).write_bytes(b"Media")
    (bundle / scheduler.MANIFEST).write_text(json.dumps(scheduler.manifest(bundle)))
    stamp = bundle / scheduler.STAMP
    stamp.touch()
    assert monitor.newest(tmp_path, deep=True) == bundle.name
    (bundle / scheduler.MEDIA).write_bytes(b"Corrupt")
    with pytest.raises(ValueError, match="контрольная сумма"):
        monitor.newest(tmp_path, deep=True)
    os.utime(stamp, (1, 1))
    with pytest.raises(ValueError, match="устарела"):
        monitor.newest(tmp_path, deep=False)
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.delenv("BACKUP_COPY_DIR", raising=False)
    monkeypatch.setenv("BACKUP_MIN_FREE_MIB", "0")
    monkeypatch.setattr(monitor, "api_healthy", lambda url: False)
    monkeypatch.setattr(monitor, "healthy_services", lambda: {"db", "nginx", "web"})
    monkeypatch.setattr(monitor, "server_errors", lambda: 3)
    problems = " ".join(monitor.inspect(deep=False))
    assert "5xx" in problems
    assert "PostgreSQL" in problems and "api" in problems and "устарела" in problems


def test_cron_preserves_unrelated_jobs_and_rejects_input_injection(scheduler):
    cron = import_module("install_cron")
    env = {
        "TLS_CERT_DIR": "/certs",
        "BACKUP_COPY_DIR": "/mnt/disk",
        "BACKUP_HEALTH_URL": "https://workshop.local/api/v1/health/",
    }
    jobs = cron.render(cron.ROOT, env)
    previous = "0 6 * * * /opt/check\n"
    result = cron.merge(previous, jobs)
    assert result.startswith(previous)
    assert result.count("backup-scheduled") == 1 and "BACKUP_REQUIRE_MOUNT=1" in result
    assert cron.merge(result, jobs) == result
    with pytest.raises(ValueError):
        cron.merge(result + previous, jobs)
    with pytest.raises(ValueError):
        cron.render(cron.ROOT, {**env, "MAILTO": "root\n* * * * * bad"})


def test_monitor_warns_before_rpo_and_checks_secondary_snapshot_age(scheduler, tmp_path):
    import json
    import os
    import time

    monitor = import_module("monitor")
    bundle = tmp_path / "full_20261213_065000_00000000000000000000000001"
    bundle.mkdir()
    (bundle / scheduler.DUMP).write_text("SQL")
    (bundle / scheduler.MEDIA).write_bytes(b"Media")
    (bundle / scheduler.MANIFEST).write_text(json.dumps(scheduler.manifest(bundle)))
    stamp = bundle / scheduler.STAMP
    stamp.touch()
    earlier = time.time() - 16 * 3600
    os.utime(stamp, (earlier, earlier))
    secondary = tmp_path / "second"
    secondary.mkdir()
    scheduler.copy_bundle(bundle, secondary)
    with pytest.raises(ValueError, match="устарела"):
        monitor.newest(secondary, deep=True)
