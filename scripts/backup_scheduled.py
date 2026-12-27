"""Плановое копирование PostgreSQL и медиа с возвратом API в исходное состояние."""

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import syslog
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import urlopen

from full_backup import COMPOSE, DUMP, MANIFEST, MEDIA, create_backup, manifest

BUNDLE = re.compile(r"full_\d{8}_\d{6}_[a-f0-9]{32}")
STAMP = ".scheduled"
FILES = {DUMP, MEDIA, MANIFEST, STAMP}


def verified(directory: Path) -> bool:
    try:
        index = directory / MANIFEST
        return (
            index.is_file()
            and not index.is_symlink()
            and json.loads(index.read_text(encoding="utf-8")) == manifest(directory)
        )
    except (OSError, ValueError):
        return False


def copy_bundle(bundle: Path, destination: Path) -> Path:
    target = destination / bundle.name
    if target.exists() or target.is_symlink():
        raise ValueError("На втором носителе уже есть комплект с этим именем.")
    with TemporaryDirectory(prefix=".copy-", dir=destination) as temporary:
        stage = Path(temporary)
        for name in (DUMP, MEDIA, MANIFEST):
            if (bundle / name).is_symlink():
                raise ValueError("В исходном комплекте обнаружена ссылка.")
            shutil.copyfile(bundle / name, stage / name)
        if not verified(stage):
            raise ValueError("Копия на втором носителе не прошла сверку SHA-256.")
        shutil.copy2(bundle / STAMP, stage / STAMP)
        stage.rename(target)
    return target


def check_capacity(directory: Path, required: int) -> None:
    if shutil.disk_usage(directory).free < required:
        raise ValueError("Недостаточно места для полного резервного комплекта.")


def rotate(directory: Path, *, days: int, keep: Path) -> None:
    if days == 0:
        return
    cutoff = datetime.now(UTC) - timedelta(days=days)
    for bundle in directory.iterdir():
        if (
            bundle == keep
            or not BUNDLE.fullmatch(bundle.name)
            or bundle.is_symlink()
            or not bundle.is_dir()
        ):
            continue
        if {path.name for path in bundle.iterdir()} != FILES:
            continue
        if datetime.fromtimestamp(bundle.stat().st_mtime, UTC) < cutoff:
            shutil.rmtree(bundle)


def compose(*args):
    subprocess.run(
        [*COMPOSE, *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def api_running() -> bool:
    completed = subprocess.run(
        [*COMPOSE, "ps", "--status", "running", "--services"],
        check=True,
        capture_output=True,
        text=True,
    )
    return "api" in completed.stdout.splitlines()


def api_healthy(url: str) -> bool:
    try:
        with urlopen(url, timeout=5) as response:
            data = json.loads(response.read(4096))
        return (
            isinstance(data, dict) and data.get("status") == "ok" and data.get("database") is True
        )
    except (URLError, OSError, ValueError):
        return False


def wait_for_api(url: str) -> None:
    limit = time.monotonic() + 60
    while not api_healthy(url):
        if time.monotonic() >= limit:
            raise ValueError("API после запуска не подтвердил доступность базы данных.")
        time.sleep(2)


def scheduled(*, root: Path, secondary: Path | None, reserve: int, keep_days: int, health_url: str):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_capacity(root, reserve)
    with (root / ".scheduled.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Другое плановое копирование уже выполняется.") from exc

        running = api_running()
        try:
            if running:
                compose("stop", "api")
            started = time.time()
            bundle = create_backup(root)
            if not verified(bundle):
                raise ValueError("Готовый комплект не прошёл сверку SHA-256.")
            (bundle / STAMP).touch()
            os.utime(bundle / STAMP, (started, started))
        finally:
            if running:
                compose("start", "api")
                wait_for_api(health_url)

        # Даже при недоступном внешнем носителе остаётся проверенный локальный комплект.
        rotate(root, days=keep_days, keep=bundle)
        target = None
        if secondary is not None:
            if not secondary.is_dir() or secondary.resolve() == root.resolve():
                raise ValueError("Нет отдельного каталога на носителе. Локальная копия готова.")
            if (
                os.getenv("BACKUP_REQUIRE_MOUNT") == "1"
                and secondary.stat().st_dev == root.stat().st_dev
            ):
                raise ValueError("Второй носитель не подключён. Локальная копия готова.")
            size = sum((bundle / name).stat().st_size for name in (DUMP, MEDIA, MANIFEST))
            check_capacity(secondary, reserve + size)
            target = copy_bundle(bundle, secondary)
            rotate(secondary, days=keep_days, keep=target)
    return bundle, target


def _integer(name: str, default: str, *, maximum: int) -> int:
    value = int(os.environ.get(name) or default)
    if not 0 <= value <= maximum:
        raise ValueError(f"{name} выходит за допустимые пределы.")
    return value


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, _interrupt)
    secondary = os.environ.get("BACKUP_COPY_DIR")
    try:
        bundle, copy = scheduled(
            root=Path(os.environ.get("BACKUP_DIR") or "backups"),
            secondary=Path(secondary) if secondary else None,
            reserve=_integer("BACKUP_MIN_FREE_MIB", "1024", maximum=1024**3) * 1024**2,
            keep_days=_integer("BACKUP_KEEP_DAYS", "30", maximum=3650),
            health_url=os.environ.get("BACKUP_HEALTH_URL") or "http://localhost/api/v1/health/",
        )
    except (KeyboardInterrupt, ValueError, OSError, subprocess.SubprocessError) as exc:
        # Docker/HTTP exception details may contain environment values.
        detail = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        syslog.syslog(syslog.LOG_ERR, f"Service Center — ошибка резервного копирования. {detail}")
        sys.stderr.write(
            f"{datetime.now(UTC).isoformat()} Ошибка планового копирования. {detail}\n"
        )
        raise SystemExit(1) from None
    status = "вторая копия сверена" if copy else "создан локальный комплект"
    sys.stdout.write(f"{datetime.now(UTC).isoformat()} {bundle.name} · {status}\n")


if __name__ == "__main__":
    main()
