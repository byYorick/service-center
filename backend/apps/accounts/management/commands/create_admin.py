from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.roles import ROLE_ADMIN
from apps.accounts.services.users import create_user, update_user


class Command(BaseCommand):
    help = (
        "Создаёт первого администратора (группа admin) или обновляет пароль "
        "существующего пользователя с этим логином."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--username", required=True, help="Логин")
        parser.add_argument("--password", required=True, help="Пароль")
        parser.add_argument("--full-name", default="Администратор", help="ФИО")
        parser.add_argument("--phone", default="", help="Телефон")

    def handle(self, *args, **options) -> None:
        username: str = options["username"]
        password: str = options["password"]
        full_name: str = options["full_name"]
        phone: str = options["phone"]

        if len(password) < 8:
            raise CommandError("Пароль должен быть не короче 8 символов")

        existing = User.objects.filter(username=username).first()
        if existing is not None:
            update_user(
                user=existing,
                full_name=full_name,
                phone=phone,
                role=ROLE_ADMIN,
                is_active=True,
                password=password,
            )
            self.stdout.write(self.style.SUCCESS(f"Обновлён администратор «{username}»"))
            return

        create_user(
            username=username,
            password=password,
            full_name=full_name,
            phone=phone,
            role=ROLE_ADMIN,
            is_active=True,
        )
        self.stdout.write(self.style.SUCCESS(f"Создан администратор «{username}»"))
