"""Проверка API из контейнера до первого применения миграций."""

import json
import os
from http.client import HTTPConnection


def main():
    host = os.getenv("ALLOWED_HOSTS", "localhost").split(",")[0].strip().lstrip(".")
    headers = {"Host": host if host and host != "*" else "localhost", "Accept": "application/json"}
    if os.getenv("HTTPS_ENABLED", "").lower() in {"true", "1", "yes", "on"}:
        headers["X-Forwarded-Proto"] = "https"
    connection = HTTPConnection("127.0.0.1", 8000, timeout=3)
    try:
        connection.request("GET", "/api/v1/health/", headers=headers)
        response = connection.getresponse()
        if response.status != 200 or json.loads(response.read(4096)) != {
            "status": "ok",
            "database": True,
        }:
            raise SystemExit(1)
    finally:
        connection.close()


if __name__ == "__main__":
    main()
