"""Первичная настройка для локального запуска Compose."""

import argparse
import os
import secrets
from pathlib import Path

ROLE_KEYS = ("SC_RUNTIME_PASSWORD", "SC_MIGRATE_PASSWORD")


def create_env(root: Path) -> None:
    password = secrets.token_hex(24)
    values = {
        **{key: secrets.token_hex(24) for key in ROLE_KEYS},
        "SECRET_KEY": secrets.token_hex(48),
        "DEBUG": "False",
        "POSTGRES_PASSWORD": password,
        "DATABASE_URL": f"postgres://service_center:{password}@db:5432/service_center",
    }
    template = (root / ".env.example").read_text(encoding="utf-8").splitlines()
    lines = []
    for line in template:
        key = line.partition("=")[0]
        lines.append(f"{key}={values.pop(key)}" if key in values else line)
    if values:
        raise ValueError("В .env.example отсутствуют обязательные настройки.")
    # Исключаем перезапись ключа и пароля уже созданной базы даже при двух запусках.
    fd = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")


def add_roles(root: Path) -> None:
    # Дописываем только недостающие переменные, сохраняя исходные байты и права.
    fd = os.open(root / ".env", os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
    with os.fdopen(fd, "a+") as file:
        if os.fstat(fd).st_mode & 0o077:
            raise SystemExit("Ограничьте доступ командой chmod 600 .env.")
        file.seek(0)
        existing = {line.partition("=")[0].strip() for line in file}
        for key in ROLE_KEYS:
            if key not in existing:
                file.write(f"\n{key}={secrets.token_hex(24)}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--add-roles", action="store_true")
    action = add_roles if parser.parse_args().add_roles else create_env
    try:
        action(Path(__file__).resolve().parents[1])
    except FileExistsError:
        raise SystemExit("Файл .env уже существует. Настройки сохранены без изменений.") from None
