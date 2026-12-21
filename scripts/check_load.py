"""Снимает p95 API на синтетической базе под пятью учётными записями."""

import json
import os
import platform
import socket
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
ROUNDS = 15


@contextmanager
def test_database(url):
    address = urlsplit(url)
    if address.scheme not in {"postgres", "postgresql"} or address.query:
        raise SystemExit("Нужен TEST_DATABASE_URL PostgreSQL без дополнительных параметров.")
    name = f"sc_load_{uuid4().hex}"
    identifier = sql.Identifier(name)
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
        try:
            yield address._replace(path=f"/{name}").geturl()
        finally:
            db.execute(sql.SQL("DROP DATABASE {}").format(identifier))


def request(base, path, *, token=None, data=None):
    headers = {"Accept": "application/json"}
    if data is not None:
        headers.update(
            {
                "Content-Type": "application/json",
                "Origin": base,
                "X-Requested-With": "XMLHttpRequest",
            }
        )
    if token:
        headers["Authorization"] = f"Bearer {token}"
    raw = json.dumps(data).encode() if data is not None else None
    with urlopen(Request(base + "/api/v1" + path, data=raw, headers=headers), timeout=20) as reply:
        return reply.status, json.load(reply)


def measure(base, fixture):
    identities = [
        request(base, "/auth/login/", data={"username": username, "password": fixture["password"]})[
            1
        ]["access"]
        for username in fixture["users"]
    ]
    # Подготовка черновиков вне замера. На каждого сотрудника выделена своя партия.
    sales = []
    for index, token in enumerate(identities):
        rows = []
        for _ in range(ROUNDS + 1):
            _, draft = request(base, "/sales/", token=token, data={})
            path = f"/sales/{draft['id']}/"
            _, item = request(
                base,
                path + "items/",
                token=token,
                data={"lot": fixture["lots"][index], "quantity": "1", "price": "10.00"},
            )
            rows.append((path, item["id"]))
        sales.append(rows)
    scenarios = (
        ("parts_list", "/parts/?page_size=25", 200, 500),
        ("parts_search", "/parts/?search=LOAD-019", 200, 500),
        ("stock_list", "/stock/?page_size=25", 200, 500),
        ("stock_search", "/stock/?search=LOAD-019", 200, 500),
        ("orders_list", "/orders/?page_size=25", 200, 500),
        ("orders_search", "/orders/?search=LOAD&page_size=25", 200, 500),
        ("global_search", "/global-search/?q=LOAD-010", 200, 500),
        ("add_work", None, 201, 1000),
        ("sale", "post/", 200, 1000),
        ("return", "returns/", 201, 1000),
    )

    def run_user(index, route, expected):
        path = route or f"/orders/{fixture['orders'][index]}/works/"
        payload = None if route else {"work_type": fixture["work"], "quantity": "1"}
        timings, errors = [], Counter()
        for attempt in range(ROUNDS + 1):
            if route in ("post/", "returns/"):
                sale_path, item_id = sales[index][attempt]
                path = sale_path + route
                payload = {"method": "cash"}
                if route == "returns/":
                    payload["items"] = [{"sale_item": item_id, "quantity": "1"}]
                    payload["comment"] = "Нагрузочная проверка"
            started = perf_counter()
            try:
                status, _ = request(base, path, token=identities[index], data=payload)
                if status != expected:
                    errors[str(status)] += 1
                elif attempt > 0:
                    timings.append((perf_counter() - started) * 1000)
            except HTTPError as exc:
                errors[str(exc.code)] += 1
            except (OSError, ValueError) as exc:
                errors[type(exc).__name__] += 1
        return timings, errors

    results = []
    with ThreadPoolExecutor(max_workers=len(identities)) as pool:
        for name, route, expected, target in scenarios:
            runs = [pool.submit(run_user, i, route, expected) for i in range(len(identities))]
            samples, failures = [], Counter()
            for future in runs:
                values, errors = future.result()
                samples.extend(values)
                failures.update(errors)
            samples.sort()
            results.append(
                {
                    "scenario": name,
                    "within_target": not failures
                    and bool(samples)
                    and samples[ceil(len(samples) * 0.95) - 1] <= target,
                    "requests": len(identities) * (ROUNDS + 1),
                    "samples": len(samples),
                    "errors": dict(failures),
                    "p50_ms": round(median(samples), 2) if samples else None,
                    "p95_ms": round(samples[ceil(len(samples) * 0.95) - 1], 2) if samples else None,
                    "target_ms": target,
                }
            )
    return results


def with_app(env, fixture):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "gunicorn",
            "config.wsgi:application",
            "--bind",
            f"127.0.0.1:{port}",
            "--workers",
            "2",
        ],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
    ) as server:
        try:
            for _ in range(60):
                try:
                    if request(base, "/health/")[1]["database"]:
                        return measure(base, fixture)
                except (URLError, OSError):
                    sleep(1)
            raise SystemExit("Сервер нагрузки не подтвердил готовность.")
        finally:
            server.terminate()


def main():
    source = os.environ.get("TEST_DATABASE_URL")
    if not source:
        raise SystemExit("Укажите отдельный тестовый PostgreSQL через TEST_DATABASE_URL.")
    with test_database(source) as url:
        env = {
            **os.environ,
            "DATABASE_URL": url,
            "DJANGO_SETTINGS_MODULE": "config.settings.prod",
            "SECRET_KEY": "django-insecure-isolated-load-only-placeholder",
            "ALLOWED_HOSTS": "127.0.0.1",
            "LOG_LEVEL": "WARNING",
        }
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            cwd=BACKEND,
            env=env,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        seed = subprocess.run(
            [sys.executable, "manage.py", "shell", "--verbosity", "0"],
            cwd=BACKEND,
            env=env,
            input=(ROOT / "scripts/load_fixture.py").read_bytes(),
            stdout=subprocess.PIPE,
            check=True,
        )
        fixture = json.loads(seed.stdout)
        # После массовой загрузки нужны актуальные оценки планировщика PostgreSQL.
        with psycopg.connect(url, autocommit=True) as db:
            db.execute("ANALYZE")
        results = with_app(env, fixture)
    output = {
        "machine": platform.platform(),
        "architecture": platform.machine(),
        "cpus": os.cpu_count(),
        "memory_mb": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1024**2,
        "workers": 2,
        "users": len(fixture["users"]),
        **fixture["counts"],
        "results": results,
    }
    sys.stdout.write(json.dumps(output, indent=2) + "\n")
    if any(row["errors"] for row in results):
        raise SystemExit("При проверке нагрузки API вернул ошибки.")


if __name__ == "__main__":
    main()
