from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.permissions import is_diagnostics_admin
from apps.knowledge.services.library import TYPES, import_documents


class Command(BaseCommand):
    help = "Импорт документов технической библиотеки из ZIP или папки"

    def add_arguments(self, parser):
        parser.add_argument("path", nargs="?", default="/app/library-import")
        parser.add_argument("--username", required=True)
        parser.add_argument("--confirm-rights", action="store_true", required=True)

    def handle(self, *args, **options):
        user = get_user_model().objects.filter(username=options["username"], is_active=True).first()
        if not user or not is_diagnostics_admin(user):
            raise CommandError("Укажите действующего администратора.")
        folder = Path(options["path"])
        files = (
            sorted(folder.iterdir(), key=lambda p: (p.name != "Service-Center-Manuals.zip", p.name))
            if folder.is_dir()
            else [folder]
        )
        count = 0
        for path in files:
            if (
                path.is_symlink()
                or not path.is_file()
                or path.suffix.lower() not in TYPES | {".zip"}
            ):
                continue
            try:
                with path.open("rb") as f:
                    stats = import_documents(user=user, file=f, limit=2048)
            except (OSError, BusinessRuleViolation) as exc:
                raise CommandError(f"{path.name} — {exc}") from exc
            self.stdout.write(
                f"{path.name} — добавлено {stats['created']}, "
                f"восстановлено {stats['restored']}, "
                f"дублей {stats['duplicates']}, пропущено {stats['skipped']}"
            )
            count += 1
        if not count:
            raise CommandError("Папка пуста или нет поддерживаемых файлов.")
