#!/bin/sh
# Только выделенная БД Service Center. Выполняется внутри db при инициализации и обновлении.
set -eu
[ "${#SC_RUNTIME_PASSWORD}" -ge 32 ] && [ "${#SC_MIGRATE_PASSWORD}" -ge 32 ] &&
  [ "$SC_RUNTIME_PASSWORD" != "$SC_MIGRATE_PASSWORD" ] &&
  [ "$SC_RUNTIME_PASSWORD" != "$POSTGRES_PASSWORD" ] &&
  [ "$SC_MIGRATE_PASSWORD" != "$POSTGRES_PASSWORD" ] &&
  [ "$POSTGRES_PASSWORD" != service_center ] || {
    echo 'Нужны разные пароли обслуживания, миграций и API. Проверьте .env.' >&2
    exit 1
  }

psql -X --set=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
BEGIN;
\getenv runtime_password SC_RUNTIME_PASSWORD
\getenv migrate_password SC_MIGRATE_PASSWORD
DO $roles$
BEGIN
  IF current_user IN ('sc_runtime','sc_migrate') OR EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname IN ('sc_runtime','sc_migrate')
      AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls
           OR oid IN (SELECT member FROM pg_auth_members))
  ) THEN
    RAISE EXCEPTION 'Проверьте служебные роли Service Center';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sc_runtime') THEN
    CREATE ROLE sc_runtime LOGIN;
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sc_migrate') THEN
    CREATE ROLE sc_migrate LOGIN;
  END IF;
END $roles$;
SET LOCAL log_statement = 'none';
SET LOCAL log_min_duration_statement = -1;
SET LOCAL password_encryption = 'scram-sha-256';
ALTER ROLE sc_runtime PASSWORD :'runtime_password';
ALTER ROLE sc_migrate PASSWORD :'migrate_password';
REVOKE CREATE ON SCHEMA public FROM PUBLIC, sc_runtime;
GRANT USAGE, CREATE ON SCHEMA public TO sc_migrate;
GRANT USAGE ON SCHEMA public TO sc_runtime;
-- После восстановления без --owner таблицы принадлежат оператору импорта.
SELECT format('ALTER TABLE public.%I OWNER TO sc_migrate', tablename)
FROM pg_tables WHERE schemaname='public' AND tableowner=current_user
  AND tablename ~ '^(accounts|auth|clients|common|diagnostics|django|equipment|finance|knowledge|loaners|orders|printing|quality|token_blacklist|trade|warehouse)_'
\gexec
ALTER DEFAULT PRIVILEGES FOR ROLE sc_migrate IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sc_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sc_migrate IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO sc_runtime;
SELECT format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO sc_runtime', tablename)
FROM pg_tables WHERE schemaname='public' AND tableowner='sc_migrate'
\gexec
SELECT format('GRANT USAGE, SELECT ON SEQUENCE public.%I TO sc_runtime', sequencename)
FROM pg_sequences WHERE schemaname='public' AND sequenceowner='sc_migrate'
\gexec
COMMIT;
SQL
