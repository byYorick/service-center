from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Проверить фактические права подключения API к PostgreSQL."

    def handle(self, *args, **options) -> None:
        if connection.vendor != "postgresql":
            raise CommandError("Требуется PostgreSQL.")
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_user = 'sc_runtime'
                    AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication
                             OR rolbypassrls)
                    AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid)
                    AND NOT has_schema_privilege('public', 'CREATE')
                    AND NOT has_database_privilege(current_database(), 'CREATE')
                    AND NOT EXISTS (
                        SELECT FROM pg_tables WHERE schemaname='public' AND tableowner=current_user
                    )
                    AND has_table_privilege('accounts_user', 'SELECT')
                    AND has_table_privilege('orders_repairorder', 'INSERT')
                    AND NOT has_table_privilege('orders_repairorder', 'TRUNCATE')
                FROM pg_roles WHERE rolname=current_user
            """)
            if cursor.fetchone() != (True,):
                raise CommandError("Проверьте права роли API и применение миграций.")
        self.stdout.write("Проверка роли API пройдена.")
