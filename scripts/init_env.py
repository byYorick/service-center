"""Первичная настройка для локального запуска Compose."""

import os
import secrets
from pathlib import Path


def create_env(root: Path) -> None:
    password = secrets.token_hex(24)
    values = {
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


if __name__ == "__main__":
    try:
        create_env(Path(__file__).resolve().parents[1])
    except FileExistsError:
        raise SystemExit("Файл .env уже существует. Настройки сохранены без изменений.") from None
