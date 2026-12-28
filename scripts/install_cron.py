"""Установка расписания в пользовательский crontab, без удаления других заданий."""

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

BEGIN = "# BEGIN service-center managed jobs"
END = "# END service-center managed jobs"
ROOT = Path(__file__).resolve().parents[1]


def render(root: Path, env: dict[str, str]) -> str:
    settings = {
        "MAILTO": env.get("MAILTO", "root"),
        "COMPOSE_FILE": env.get("COMPOSE_FILE", "docker-compose.yml:docker-compose.https.yml"),
        "SC_BIND_IP": env.get("SC_BIND_IP", "127.0.0.1"),
        "TLS_CERT_DIR": env.get("TLS_CERT_DIR", ""),
        "BACKUP_DIR": env.get("BACKUP_DIR", "backups"),
        "BACKUP_COPY_DIR": env.get("BACKUP_COPY_DIR", ""),
        "BACKUP_HEALTH_URL": env.get("BACKUP_HEALTH_URL", ""),
        "BACKUP_MIN_FREE_MIB": env.get("BACKUP_MIN_FREE_MIB", "1024"),
        "BACKUP_KEEP_DAYS": env.get("BACKUP_KEEP_DAYS", "30"),
    }
    if not all(
        re.fullmatch(r"[a-zA-Z0-9._/@:+-]+", value) for value in [str(root), *settings.values()]
    ):
        raise ValueError("Укажите TLS_CERT_DIR, BACKUP_COPY_DIR и BACKUP_HEALTH_URL без пробелов.")
    url = urlsplit(settings["BACKUP_HEALTH_URL"])
    if url.scheme != "https" or not url.hostname or url.username or url.path != "/api/v1/health/":
        raise ValueError("Нужен адрес https://имя-сервера/api/v1/health/ без пароля.")
    if not all(Path(settings[key]).is_absolute() for key in ("TLS_CERT_DIR", "BACKUP_COPY_DIR")):
        raise ValueError("Для сертификатов и второго носителя нужны абсолютные пути.")
    template = (root / "scripts/backup.cron.example").read_text()
    lines = []
    for line in template.splitlines():
        if line.startswith("#") or not line:
            continue
        key = line.partition("=")[0]
        if key in settings:
            line = f"{key}={settings[key]}"
        lines.append(line.replace("cd /opt/service-center ", f"cd {root} "))
    return "\n".join([BEGIN, *lines, END, ""])


def merge(existing: str, jobs: str) -> str:
    if BEGIN in existing or END in existing:
        head, _, tail = existing.partition(BEGIN)
        if existing.count(BEGIN) != 1 or tail.count(END) != 1 or tail.partition(END)[2].strip():
            raise ValueError("Проверьте границы блока Service Center в crontab.")
        existing = head
    if "backup-scheduled" in existing or "/scripts/backup.sh" in existing:
        raise ValueError("Уже есть расписание резервного копирования. Проверьте crontab.")
    return existing.rstrip() + "\n" + jobs


def main():
    jobs = render(ROOT, dict(os.environ))
    current = subprocess.run(
        ["crontab", "-l"], env={**os.environ, "LC_ALL": "C"}, capture_output=True, text=True
    )
    if current.returncode and not (
        current.returncode == 1 and current.stderr.startswith("no crontab for ")
    ):
        raise ValueError("Не удалось прочитать пользовательский crontab.")
    subprocess.run(["crontab", "-"], input=merge(current.stdout, jobs), text=True, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Расписание не установлено. {exc}")
