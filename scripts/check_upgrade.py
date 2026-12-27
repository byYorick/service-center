"""Проверка обновления приложения на синтетической базе, созданной из ревизии 2.0."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "0e8971a7ccead8369c5c358dfcbd8c53c1bb89a5"
PREVIOUS_CANDIDATE = "1af53cf828bf6d873e2fb390c591a9b0532a2c23"
SNAPSHOT = ROOT / "scripts" / "upgrade_snapshot.py"


def run_manage(
    backend: Path, db_url: str, *args: str, capture: bool = False, snapshot_mode: str | None = None
) -> str:
    env = {
        **os.environ,
        "DATABASE_URL": db_url,
        "SECRET_KEY": "django-insecure-upgrade-smoke-test-only-secret",
    }
    if snapshot_mode is None:
        env.pop("SC_PILOT_SNAPSHOT", None)
    else:
        env["SC_PILOT_SNAPSHOT"] = snapshot_mode
    result = subprocess.run(
        [sys.executable, "manage.py", *args, "--settings=config.settings.prod"],
        cwd=backend,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout


def snapshot(
    backend: Path, db_url: str, *, mode: str | None = None, script: Path = SNAPSHOT
) -> dict:
    return json.loads(
        run_manage(
            backend,
            db_url,
            "shell",
            "--verbosity",
            "0",
            "--command",
            f"import runpy; runpy.run_path({str(script)!r}, run_name='__main__')",
            capture=True,
            snapshot_mode=mode,
        )
    )


def check_upgrade(old: Path, db_url: str) -> None:
    current = ROOT / "backend"
    run_manage(old, db_url, "migrate", "--noinput")
    run_manage(old, db_url, "seed_demo", "--clients", "5", "--orders", "15")
    run_manage(old, db_url, "import_zip_catalog")
    before = snapshot(old, db_url)
    legacy_before = snapshot(old, db_url, mode="legacy")["sections"]
    empty = [section for section, rows in before.items() if not rows]
    if empty:
        raise SystemExit(f"Недостаточно данных для сравнения: {', '.join(empty)}")

    run_manage(current, db_url, "migrate", "--noinput")
    run_manage(current, db_url, "migrate", "--check")
    after = snapshot(current, db_url)
    expected_skus = [[part[0], part[1]] for part in before["parts"]]
    if after.get("component_skus") != expected_skus:
        raise SystemExit("SKU после миграции не совпадают с артикулами исходного каталога.")
    if len(after.get("zip_skus", [])) != 227:
        raise SystemExit("После миграции ожидались все 227 позиций справочника ZIP.")
    if after.get("addressed_legacy_movements") != 0:
        raise SystemExit("Часть исторических движений не перенесена в UNPLACED своего склада.")
    if after.get("addressed_balances") != before["stock_balances"]:
        raise SystemExit("Агрегация адресных остатков отличается от прежних остатков.")
    for key in ("reservation_records", "requirement_records", "rewritten_order_parts"):
        if after.get(key) != 0:
            raise SystemExit("Миграция изменила историю расхода или создала резервы.")
    for key in ("purchase_requests", "supplier_offers", "rewritten_purchase_items"):
        if after.get(key) != 0:
            raise SystemExit("Миграция изменила позиции исторических закупок или создала планы.")
    for key in (
        "equipment_catalog_records",
        "classified_legacy_devices",
        "classified_legacy_orders",
    ):
        if after.get(key) != 0:
            raise SystemExit("Миграция присвоила историческому оборудованию ревизию или адрес.")
    if after.get("diagnostic_records") != 0:
        raise SystemExit("Миграция создала записи диагностики для исторических заказов.")
    if after.get("quality_records") != 0:
        raise SystemExit("Миграция создала протоколы, результаты или случаи для старых ремонтов.")
    expected_templates = [
        [code, 1] for code in ("basic", "inverter", "power-station", "power-supply", "ups")
    ]
    if sorted(after.get("quality_templates", [])) != expected_templates:
        raise SystemExit(
            "Ожидались базовый шаблон и четыре шаблона испытаний оборудования версии 1."
        )
    changed = [section for section in before if before[section] != after.get(section)]
    if changed:
        raise SystemExit(f"После обновления изменились данные: {', '.join(changed)}")
    legacy_after = snapshot(current, db_url, mode="legacy")["sections"]
    changed = [
        section for section in legacy_before if legacy_before[section] != legacy_after.get(section)
    ]
    if changed:
        raise SystemExit(f"Контрольные отпечатки обновления различаются: {', '.join(changed)}")

    sys.stdout.write(f"Обновление с {BASELINE[:7]} проверено, совпали разделы: {len(before)}.\n")


def check_candidate_upgrade(old: Path, db_url: str) -> None:
    current = ROOT / "backend"
    script = old.parent / "scripts" / "upgrade_snapshot.py"
    run_manage(old, db_url, "migrate", "--noinput")
    run_manage(old, db_url, "seed_demo", "--clients", "5", "--orders", "15")
    run_manage(old, db_url, "import_zip_catalog")
    before = snapshot(old, db_url, mode="restore", script=script)["sections"]
    run_manage(current, db_url, "migrate", "--noinput")
    run_manage(current, db_url, "migrate", "--check")
    after = snapshot(current, db_url, mode="restore")["sections"]
    changed = [section for section in before if before[section] != after.get(section)]
    if changed:
        raise SystemExit(f"После обновления кандидата изменились разделы: {', '.join(changed)}")
    run_manage(current, db_url, "migrate", "--noinput")
    if after != snapshot(current, db_url, mode="restore")["sections"]:
        raise SystemExit("Повторный запуск миграций изменил данные кандидата.")
    sys.stdout.write(
        f"Обновление с {PREVIOUS_CANDIDATE[:7]} проверено, совпали разделы: {len(before)}.\n"
    )


def main() -> None:
    connection_url = os.environ.get("UPGRADE_DATABASE_URL") or os.environ.get("TEST_DATABASE_URL")
    if not connection_url:
        raise SystemExit("Укажите UPGRADE_DATABASE_URL для тестового сервера PostgreSQL.")
    parsed = urlsplit(connection_url)
    if parsed.scheme not in {"postgres", "postgresql"} or "dbname" in parse_qs(parsed.query):
        raise SystemExit("Нужен URL PostgreSQL, где имя базы указано в пути.")

    with psycopg.connect(connection_url, autocommit=True) as connection:
        for revision, check in (
            (BASELINE, check_upgrade),
            (PREVIOUS_CANDIDATE, check_candidate_upgrade),
        ):
            database = f"sc_upgrade_{uuid4().hex}"
            target = parsed._replace(path=f"/{database}").geturl()
            name = sql.Identifier(database)
            args = ["backend"]
            if revision == PREVIOUS_CANDIDATE:
                args.append("scripts/upgrade_snapshot.py")
            archive = subprocess.check_output(["git", "archive", revision, *args], cwd=ROOT)
            with TemporaryDirectory(prefix="sc-upgrade-") as directory:
                subprocess.run(["tar", "-xf", "-", "-C", directory], input=archive, check=True)
                connection.execute(sql.SQL("CREATE DATABASE {}").format(name))
                try:
                    check(Path(directory) / "backend", target)
                finally:
                    connection.execute(sql.SQL("DROP DATABASE {}").format(name))


if __name__ == "__main__":
    main()
