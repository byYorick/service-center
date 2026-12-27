"""Проверка из cron от имени оператора, без передачи секретов в журнал."""

import argparse
import os
import socket
import ssl
import subprocess
import sys
import syslog
import time
from pathlib import Path
from urllib.parse import urlsplit

from backup_scheduled import BUNDLE, FILES, STAMP, api_healthy, check_capacity, verified
from full_backup import COMPOSE

SERVICES = {"db", "api", "web", "nginx"}


def healthy_services() -> set[str]:
    result = subprocess.run(
        [*COMPOSE, "ps", "--format", "{{.Service}} {{.State}} {{.Health}}"],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return {
        row.split()[0] for row in result.stdout.splitlines() if row.endswith(" running healthy")
    }


def server_errors() -> int:
    result = subprocess.run(
        [
            *COMPOSE,
            "logs",
            "--no-log-prefix",
            "--no-color",
            "--since",
            "5m",
            "--tail",
            "5000",
            "nginx",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    # Формат sc_safe. В сообщение оператору попадает только число ошибок.
    count = 0
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 5 and fields[2].isdecimal() and 500 <= int(fields[2]) < 600:
            count += 1
    return count


def newest(directory: Path, *, deep: bool) -> str:
    candidates = [
        path
        for path in directory.iterdir()
        if BUNDLE.fullmatch(path.name) and not path.is_symlink() and (path / STAMP).is_file()
    ]
    if not candidates:
        raise ValueError("Нет плановой копии.")
    latest = max(candidates, key=lambda p: p.name)
    if any((latest / name).is_symlink() or not (latest / name).is_file() for name in FILES):
        raise ValueError("Комплект неполный.")
    age = time.time() - (latest / STAMP).stat().st_mtime
    if not 0 <= age <= 15 * 3600:
        raise ValueError("Последняя копия устарела или дата некорректна.")
    if deep and not verified(latest):
        raise ValueError("Ошибочная контрольная сумма.")
    return latest.name


def certificate_expiring(url: str) -> bool:
    target = urlsplit(url)
    if not target.hostname:
        raise ValueError("Укажите имя сервера HTTPS.")
    context = ssl.create_default_context()
    with socket.create_connection((target.hostname, target.port or 443), timeout=5) as conn:
        with context.wrap_socket(conn, server_hostname=target.hostname) as tls:
            expires = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
    return expires - time.time() <= 14 * 86400


def inspect(*, deep: bool) -> list[str]:
    alerts = []
    url = os.getenv("BACKUP_HEALTH_URL") or "http://localhost/api/v1/health/"
    if not api_healthy(url):
        alerts.append("API или PostgreSQL недоступны.")
    try:
        missing = SERVICES - healthy_services()
        if missing:
            alerts.append("Нет подтверждения готовности: " + ", ".join(sorted(missing)))
        failures = server_errors()
        if failures:
            alerts.append(f"Ответы HTTP 5xx за последние пять минут: {failures}.")
    except (OSError, subprocess.SubprocessError):
        alerts.append("Не удалось проверить Docker.")
    reserve = int(os.getenv("BACKUP_MIN_FREE_MIB") or "1024") * 1024**2
    if reserve < 0:
        raise ValueError
    primary = Path(os.getenv("BACKUP_DIR") or "backups")
    secondary = os.getenv("BACKUP_COPY_DIR")
    locations = {"Сервер": Path.cwd(), "Локальный архив": primary}
    if secondary:
        locations["Второй носитель"] = Path(secondary)
    else:
        alerts.append("Не задан BACKUP_COPY_DIR.")
    copies = set()
    for label, directory in locations.items():
        try:
            check_capacity(directory, reserve)
            if label != "Сервер":
                copies.add(newest(directory, deep=deep))
        except OSError:
            alerts.append(f"{label}. Каталог недоступен.")
        except ValueError as exc:
            alerts.append(f"{label}. {exc}")
    if len(copies) > 1:
        alerts.append("Второй носитель отстаёт от локального архива.")
    if secondary and primary.is_dir() and Path(secondary).is_dir():
        if primary.stat().st_dev == Path(secondary).stat().st_dev:
            alerts.append("Обе копии находятся на одной файловой системе.")
    if deep:
        if urlsplit(url).scheme != "https":
            alerts.append("Для допуска к HTTPS укажите защищённый адрес проверки.")
        else:
            try:
                if certificate_expiring(url):
                    alerts.append("До истечения сертификата осталось не более 14 дней.")
            except (OSError, ValueError):
                alerts.append("Не удалось подтвердить сертификат HTTPS.")
        env_path = Path(".env")
        if (
            env_path.is_symlink()
            or env_path.stat().st_mode & 0o077
            or env_path.stat().st_uid != os.getuid()
        ):
            alerts.append("Ограничьте доступ к .env владельцем файла.")
        credentials = subprocess.run(
            [
                *COMPOSE,
                "exec",
                "-T",
                "api",
                "python",
                "-c",
                "import os,sys; from urllib.parse import urlsplit; "
                "password=urlsplit(os.environ['DATABASE_URL']).password; "
                "hosts=os.getenv('ALLOWED_HOSTS','').split(','); "
                "sys.exit(not password or password=='service_center' or "
                "os.getenv('HTTPS_ENABLED') != 'true' or "
                "any(k in os.environ for k in ('POSTGRES_PASSWORD','SC_MIGRATE_PASSWORD')) or "
                "any(host.strip() in ('','*') for host in hosts))",
            ],
            capture_output=True,
            timeout=20,
        )
        if credentials.returncode:
            alerts.append("Проверьте пароль PostgreSQL и список ALLOWED_HOSTS.")
        for args in (
            ["check", "--deploy", "--fail-level", "WARNING"],
            ["migrate", "--check"],
            ["check_runtime_role"],
        ):
            result = subprocess.run(
                [*COMPOSE, "exec", "-T", "api", "python", "manage.py", *args],
                capture_output=True,
                timeout=90,
            )
            if result.returncode:
                alerts.append("Ошибка manage.py " + " ".join(args))
    return alerts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deep", action="store_true", help="Проверить хеши, HTTPS и Django")
    args = parser.parse_args()
    try:
        alerts = inspect(deep=args.deep)
    except (ValueError, OSError, subprocess.SubprocessError):
        alerts = ["Не удалось завершить проверку. Проверьте конфигурацию и доступ к Docker."]
    if alerts:
        message = "Service Center — " + " ".join(alerts)
        syslog.syslog(syslog.LOG_ERR, message)
        sys.stderr.write(message + "\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
