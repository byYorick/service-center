"""Локальное рабочее место. Установка и блокировка экземпляра — в Windows.ps1."""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import webbrowser
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PG_VERSION = "16.16-1"
PG_SHA256 = "5c0d06f3d26a929ecb36dd931409f1e51a4181355794a259b90aae8bffc57a9f"
DATABASE = "service_center"
HOST = "127.0.0.1"


def prepare_postgres(data: Path):
    """Дистрибутив EDB, без регистрации службы и изменения системного PATH."""
    from urllib.request import urlopen

    package = f"postgresql-{PG_VERSION}-windows-x64-binaries.zip"
    url = f"https://get.enterprisedb.com/postgresql/{package}"
    with TemporaryDirectory(dir=data) as tmp:
        archive = Path(tmp) / package
        sys.stdout.write("Загрузка PostgreSQL 16 для Windows x64…\n")
        with urlopen(url, timeout=120) as source, archive.open("wb") as target:
            shutil.copyfileobj(source, target)
        with archive.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != PG_SHA256:
                raise SystemExit("Контрольная сумма PostgreSQL не совпала. Установка остановлена.")
        with ZipFile(archive) as source:
            for name in source.namelist():
                if name.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/")):
                    source.extract(name, tmp)
        extracted = Path(tmp) / "pgsql"
        if not (extracted / "bin" / "initdb.exe").is_file():
            raise SystemExit("Не найден initdb в архиве PostgreSQL.")
        extracted.rename(data / "pgsql")


def credentials(data, install):
    config = data / "settings.json"
    if not config.exists():
        if not install or (data / "pgdata").exists() or (data / "media").exists():
            raise SystemExit("Нет settings.json. Проверьте каталог данных и резервную копию.")
        values = {key: secrets.token_hex(48) for key in ("secret", "owner", "app")}
        with config.open("x", encoding="utf-8") as file:
            json.dump(values, file)
    return json.loads(config.read_text(encoding="utf-8"))


def backup(data):
    cluster = data / "pgdata"
    if not (cluster / "PG_VERSION").is_file() or (cluster / "postmaster.pid").exists():
        raise SystemExit("База не установлена или ещё работает. Закройте приложение через Ctrl+C.")
    backups = data / "backups"
    backups.mkdir(exist_ok=True)
    name = datetime.now().strftime("service-center-%Y%m%d-%H%M%S-%f.zip")
    with TemporaryDirectory(dir=backups) as tmp:
        archive = Path(tmp) / name
        with ZipFile(archive, "x", ZIP_DEFLATED, compresslevel=3) as target:
            target.write(data / "settings.json", "settings.json")
            for folder in (cluster, data / "media"):
                for entry in folder.rglob("*"):
                    if entry.is_symlink() or entry.is_junction():
                        raise SystemExit("Ссылка внутри каталога данных. Проверьте настройки.")
                    target.write(entry, entry.relative_to(data))
        with ZipFile(archive) as check:
            if check.testzip() is not None:
                raise SystemExit("Не удалось проверить резервную копию.")
        archive.rename(backups / name)
    sys.stdout.write(f"Копия проверена: {backups / name}\n")


def pg_command(bin_dir, command, *args, **kwargs):
    exe = bin_dir / (command + (".exe" if os.name == "nt" else ""))
    if os.name == "nt":
        # Дочерние процессы PostgreSQL должны видеть библиотеки своего комплекта.
        kwargs["env"] = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
    # Ctrl+C в консоли приложения не должен одновременно останавливать базу.
    if command == "pg_ctl" and os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.run([exe, *args], check=True, **kwargs)
    except subprocess.CalledProcessError as error:
        if os.name == "nt" and error.returncode == 0xC0000135:
            raise SystemExit(
                f"Windows не загрузила библиотеку для {exe.name}. "
                "Проверьте комплект PostgreSQL 16 и Microsoft Visual C++ Redistributable x64."
            ) from error
        raise


def initialize(bin_dir, data, password):
    with TemporaryDirectory(dir=data) as tmp:
        pwfile = Path(tmp) / "password"
        pwfile.write_text(password + "\n", encoding="ascii")
        stage = Path(tmp) / "cluster"
        pg_command(
            bin_dir,
            "initdb",
            "-D",
            stage,
            "-U",
            "sc_owner",
            "--pwfile",
            pwfile,
            "-A",
            "scram-sha-256",
            "-E",
            "UTF8",
            "--locale=C",
            "--locale-provider=icu",
            "--icu-locale=ru-RU",
        )
        stage.rename(data / "pgdata")


def provision(cluster, port, keys, install):
    import psycopg
    from psycopg import sql

    with psycopg.connect(
        host=HOST,
        port=port,
        user="sc_owner",
        password=keys["owner"],
        dbname="postgres",
        autocommit=True,
        connect_timeout=5,
    ) as db:
        location = db.execute("SHOW data_directory").fetchone()[0]
        if not Path(location).samefile(cluster):
            raise SystemExit("На порту обнаружен другой экземпляр PostgreSQL.")
        if install:
            if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='sc_app'").fetchone():
                db.execute(
                    sql.SQL("CREATE ROLE sc_app LOGIN PASSWORD {}").format(sql.Literal(keys["app"]))
                )
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", [DATABASE]).fetchone():
                db.execute(
                    sql.SQL("CREATE DATABASE {} OWNER sc_app").format(sql.Identifier(DATABASE))
                )


def stop_postgres(bin_dir, cluster):
    pid_file = cluster / "postmaster.pid"
    if pid_file.exists():
        try:
            pg_command(
                bin_dir, "pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop", capture_output=True
            )
            return
        except subprocess.CalledProcessError as error:
            # Сервер мог завершиться между проверкой и запуском pg_ctl.
            if pid_file.exists():
                raise SystemExit(
                    f"Ошибка остановки PostgreSQL (код {error.returncode}). "
                    "Проверьте postgres.log перед обновлением."
                ) from None
    try:
        pg_command(bin_dir, "pg_ctl", "-D", cluster, "status", capture_output=True)
    except subprocess.CalledProcessError as error:
        if error.returncode == 3 and not pid_file.exists():
            return
    raise SystemExit("Не удалось подтвердить остановку PostgreSQL. Проверьте postgres.log.")


@contextmanager
def database(bin_dir, data, port, keys, install):
    cluster = data / "pgdata"
    if not cluster.exists():
        if not install or (data / "media").exists():
            raise SystemExit("Нет каталога базы. Восстановите данные или выполните установку.")
        initialize(bin_dir, data, keys["owner"])
    if (cluster / "PG_VERSION").read_text().strip() != "16":
        raise SystemExit("Для этого каталога нужна другая версия PostgreSQL.")
    if (cluster / "postmaster.pid").exists():
        # После закрытия окна терминала сервер мог остаться в работе.
        status = subprocess.run(
            [bin_dir / ("pg_ctl.exe" if os.name == "nt" else "pg_ctl"), "-D", cluster, "status"],
            stdout=subprocess.DEVNULL,
        )
        if status.returncode == 0:
            provision(cluster, port, keys, False)
            stop_postgres(bin_dir, cluster)
        elif status.returncode != 3:
            raise SystemExit("Не удалось определить состояние базы.")
    if install and (data / "media").is_dir():
        if (cluster / "postmaster.pid").exists():
            raise SystemExit("Сначала запустите Start.cmd для восстановления после сбоя.")
        backup(data)
    pg_command(
        bin_dir,
        "pg_ctl",
        "-D",
        cluster,
        "-l",
        data / "postgres.log",
        "-o",
        f"-h {HOST} -p {port}",
        "-w",
        "start",
    )
    try:
        provision(cluster, port, keys, install)
        yield
    finally:
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            stop_postgres(bin_dir, cluster)
            sys.stdout.write("PostgreSQL остановлен.\n")
        finally:
            signal.signal(signal.SIGINT, previous)


def setup_app(data, keys, pg_port, install):
    import django
    from django.core.management import call_command

    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.update(
        DJANGO_SETTINGS_MODULE="config.settings.windows",
        SECRET_KEY=keys["secret"],
        DATABASE_URL=f"postgres://sc_app:{keys['app']}@{HOST}:{pg_port}/{DATABASE}",
        SC_DATA=str(data),
    )
    django.setup()
    from django.conf import settings

    if not (settings.WINDOWS_DIST / "index.html").is_file():
        raise SystemExit("Нет сборки интерфейса. Запустите Install.cmd.")
    call_command("check")
    if install:
        from apps.accounts.models import User
        from apps.accounts.roles import ROLE_ADMIN
        from apps.documents.services.render import render

        pdf = render(
            template_name="documents/base.html",
            context={"title": "Проверка печати", "printed_at": datetime.now()},
        )
        if not pdf.startswith(b"%PDF"):
            raise SystemExit("Не удалось создать PDF.")
        settings.MEDIA_ROOT.mkdir(exist_ok=True)
        call_command("migrate", interactive=False)
        if not User.objects.filter(is_active=True, groups__name=ROLE_ADMIN).exists():
            call_command("create_admin", username="admin", new_only=True)
    else:
        call_command("migrate", check_unapplied=True, interactive=False)


def serve(port):
    from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler
    from django.core.wsgi import get_wsgi_application

    url = f"http://{HOST}:{port}/"
    with ThreadedWSGIServer((HOST, port), WSGIRequestHandler, allow_reuse_address=False) as server:
        server.set_app(get_wsgi_application())
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            client = build_opener(ProxyHandler({}))
            with client.open(url + "api/v1/health/", timeout=20) as response:
                if json.load(response).get("database") is not True:
                    raise SystemExit("API не подтвердил доступность базы.")
            with client.open(url, timeout=10) as response:
                if b'id="root"' not in response.read():
                    raise SystemExit("Интерфейс недоступен.")
            sys.stdout.write(f"Сервисный центр: {url}\nДля завершения нажмите Ctrl+C.\n")
            sys.stdout.flush()
            if not os.getenv("SC_NO_BROWSER"):
                webbrowser.open(url)
            while worker.is_alive():
                worker.join(timeout=0.5)
        except KeyboardInterrupt:
            sys.stdout.write("Завершение работы сервера…\n")
        finally:
            server.shutdown()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "start", "backup"])
    args = parser.parse_args()
    data = Path(os.environ["SC_DATA"]).resolve()
    if args.action == "backup":
        backup(data)
        return
    install = args.action == "install"
    pg_port = int(os.environ.get("SC_DB_PORT", "55432"))
    port = int(os.environ.get("SC_PORT", "8765"))
    if not 1024 <= pg_port <= 65535 or not 1024 <= port <= 65535 or port == pg_port:
        raise SystemExit("Укажите разные порты в диапазоне 1024–65535.")
    bin_dir = Path(os.environ.get("PG_BIN") or data / "pgsql" / "bin").resolve()
    if install and not bin_dir.is_dir() and not os.getenv("PG_BIN"):
        prepare_postgres(data)
    keys = credentials(data, install)
    with database(bin_dir, data, pg_port, keys, install):
        from django.db import connections

        try:
            setup_app(data, keys, pg_port, install)
            if not install:
                serve(port)
        finally:
            if os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.windows":
                connections.close_all()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.stdout.write("Работа завершена.\n")
