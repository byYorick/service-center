"""Комплект резервной копии PostgreSQL и файлов приложения."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

DUMP = "database.sql"
MEDIA = "media.tar"
MANIFEST = "manifest.json"
COMPOSE = ["docker", "compose"]
MAKE = ["make", "--no-print-directory"]


def file_hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def manifest(directory: Path) -> dict:
    files = {}
    for name in (DUMP, MEDIA):
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"В комплекте отсутствует обычный файл {name}.")
        files[name] = file_hash(path)
    return {"version": 1, "sha256": files}


def ensure_api_stopped() -> None:
    services = subprocess.check_output(
        [*COMPOSE, "ps", "--status", "running", "--services"], text=True
    )
    if "api" in services.splitlines():
        raise ValueError("Для согласованного бэкапа остановите запись и контейнер api.")


def create_backup(directory: Path) -> Path:
    ensure_api_stopped()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    destination = directory / f"full_{stamp}_{uuid4().hex}"
    with TemporaryDirectory(prefix=".full-", dir=directory) as temporary:
        stage = Path(temporary)
        dump = subprocess.check_output([*MAKE, "backup", f"BACKUP_DIR={stage}"], text=True)
        Path(dump.strip()).rename(stage / DUMP)
        with (stage / MEDIA).open("wb") as archive:
            subprocess.run(
                [
                    *COMPOSE,
                    "run",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "--entrypoint",
                    "tar",
                    "api",
                    "-cf",
                    "-",
                    "-C",
                    "/app/media",
                    ".",
                ],
                stdout=archive,
                check=True,
            )
        with tarfile.open(stage / MEDIA, mode="r:") as archive:
            for member in archive:
                filter_media(member, temporary)
        ensure_api_stopped()
        (stage / MANIFEST).write_text(json.dumps(manifest(stage)) + "\n", encoding="utf-8")
        stage.rename(destination)
    return destination


def filter_media(member: tarfile.TarInfo, destination: str) -> tarfile.TarInfo:
    if not (member.isfile() or member.isdir()):
        raise tarfile.FilterError("В архиве медиа допустимы только файлы и каталоги.")
    return tarfile.data_filter(member, destination)


def restore_backup(bundle: Path, database: str, media_destination: Path) -> None:
    if json.loads((bundle / MANIFEST).read_text(encoding="utf-8")) != manifest(bundle):
        raise ValueError("Контрольные суммы комплекта не совпадают.")
    with TemporaryDirectory(prefix=".restore-", dir=media_destination.parent) as temporary:
        stage = Path(temporary)
        with tarfile.open(bundle / MEDIA, mode="r:") as archive:
            archive.extractall(stage, filter=filter_media)
        media_destination.mkdir(mode=0o700)
        try:
            subprocess.run(
                [*MAKE, "restore", f"FILE={bundle / DUMP}", f"RESTORE_DB={database}"],
                check=True,
            )
            stage.rename(media_destination)
        except (OSError, subprocess.CalledProcessError):
            if media_destination.is_dir() and not any(media_destination.iterdir()):
                media_destination.rmdir()
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "restore"))
    action = parser.parse_args().action
    os.umask(0o077)
    try:
        if action == "backup":
            directory = Path(os.environ.get("BACKUP_DIR") or "backups")
            sys.stdout.write(f"{create_backup(directory)}\n")
        else:
            bundle = os.environ.get("FILE")
            database = os.environ.get("RESTORE_DB")
            media = os.environ.get("RESTORE_MEDIA_DIR")
            if not (bundle and database and media):
                raise ValueError("Укажите FILE, RESTORE_DB и RESTORE_MEDIA_DIR.")
            restore_backup(Path(bundle), database, Path(media))
            sys.stdout.write(f"Медиа восстановлены в каталог {media}\n")
    except (OSError, ValueError, tarfile.TarError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Ошибка резервного копирования или восстановления. {error}") from error


if __name__ == "__main__":
    main()
