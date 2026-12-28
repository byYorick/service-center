from __future__ import annotations

from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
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
        parser.add_argument("--password", help="Без параметра пароль запрашивается в терминале")
        parser.add_argument("--new-only", action="store_true", help="Только новый пользователь")
        parser.add_argument("--full-name", default="Администратор", help="ФИО")
        parser.add_argument("--phone", default="", help="Телефон")

    def handle(self, *args, **options) -> None:
        username: str = options["username"]
        password: str = options["password"]
        full_name: str = options["full_name"]
        phone: str = options["phone"]

        existing = User.objects.filter(username=username).first()
        if existing is not None and options["new_only"]:
            raise CommandError("Логин уже занят. Существующая учётная запись не изменена.")
        if password is None:
            password = getpass("Пароль администратора: ")
            if password != getpass("Повторите пароль: "):
                raise CommandError("Пароли не совпадают.")
        try:
            validate_password(password, existing or User(username=username))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc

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
