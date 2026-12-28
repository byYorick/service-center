.PHONY: init-env first-start up up-dev up-dev-demo down build migrate makemigrations superuser shell lint test api-types backup backup-db backup-db-files restore backup-smoke backup-full backup-scheduled restore-full install-dev upgrade-smoke load-smoke

COMPOSE = docker compose
COMPOSE_DEV = docker compose -f docker-compose.dev.yml
COMPOSE_DEV_DEMO = docker compose -f docker-compose.dev.yml -f docker-compose.dev.demo.yml
DEMO_ADMIN_PASSWORD ?= 12345678
BACKUP_DIR ?= backups
export BACKUP_DIR FILE RESTORE_DB RESTORE_MEDIA_DIR
BACKEND_VENV = backend/.venv
BACKEND_PIP = $(BACKEND_VENV)/bin/pip
BACKEND_RUFF = $(BACKEND_VENV)/bin/ruff
BACKEND_PYTEST = $(BACKEND_VENV)/bin/pytest

init-env:
	python3 scripts/init_env.py

.PHONY: role-env db-roles
role-env:
	python3 scripts/init_env.py --add-roles

db-roles:
	$(COMPOSE) up -d --wait db
	$(COMPOSE) exec -T db sh /docker-entrypoint-initdb.d/10-roles.sh

first-start: init-env
	$(MAKE) migrate
	$(COMPOSE) up --build -d --wait
	$(COMPOSE) exec api python manage.py create_admin --username admin --new-only

up:
	$(COMPOSE) up --build -d

up-dev:
	$(COMPOSE_DEV) up --build

up-dev-demo:
	$(COMPOSE_DEV_DEMO) up --build -d --wait
	$(COMPOSE_DEV_DEMO) exec -T api python manage.py migrate --noinput
	$(COMPOSE_DEV_DEMO) exec -T api python manage.py create_admin --username admin --password "$(DEMO_ADMIN_PASSWORD)"
	$(COMPOSE_DEV_DEMO) exec -T api python manage.py seed_demo
	@printf '%s\n' "Демо-стек: http://localhost:5174  admin / $(DEMO_ADMIN_PASSWORD)"

down:
	$(COMPOSE) down
	-$(COMPOSE) -f docker-compose.yml -f .compose-ports.override.yml down
	-$(COMPOSE_DEV) down
	-$(COMPOSE_DEV_DEMO) down

build:
	$(COMPOSE) build

migrate: db-roles
	$(COMPOSE) run --rm --build migrate

makemigrations:
	$(COMPOSE) run --rm api python manage.py makemigrations

superuser:
	$(COMPOSE) run --rm api python manage.py createsuperuser

shell:
	$(COMPOSE) run --rm api python manage.py shell

install-dev:
	python3 -m venv $(BACKEND_VENV)
	$(BACKEND_PIP) install -c backend/constraints.txt -e "./backend[dev]"
	$(BACKEND_PIP) check
	cd frontend && npm ci

lint:
	@test -x $(BACKEND_RUFF) || (echo "Нет backend/.venv. Выполните: make install-dev" && exit 1)
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	$(BACKEND_RUFF) check --config backend/pyproject.toml scripts
	$(BACKEND_RUFF) format --check --config backend/pyproject.toml scripts
	cd frontend && npm run lint

test:
	@test -x $(BACKEND_PYTEST) || (echo "Нет backend/.venv. Выполните: make install-dev" && exit 1)
	cd backend && .venv/bin/pytest $(ARGS)

upgrade-smoke:
	$(BACKEND_VENV)/bin/python scripts/check_upgrade.py

load-smoke:
	$(BACKEND_VENV)/bin/python scripts/check_load.py

api-types:
	@set -eu; schema=$$(mktemp ./backend/schema.XXXXXXXX.yaml); \
	trap 'rm -f -- "$$schema"' EXIT; \
	$(BACKEND_VENV)/bin/python backend/manage.py spectacular --validate --fail-on-warn --file "$$schema"; \
	frontend/node_modules/.bin/openapi-typescript "$$schema" -o frontend/src/api/generated/schema.ts

backup backup-db:
	@set -eu; umask 077; \
	mkdir -p "$$BACKUP_DIR"; \
	temp=$$(mktemp "$$BACKUP_DIR/.backup.XXXXXXXX"); \
	trap 'rm -f -- "$$temp"' EXIT; \
	$(COMPOSE) exec -T db sh -ec 'exec pg_dump --no-owner --no-acl -U "$$POSTGRES_USER" --dbname="$$POSTGRES_DB"' > "$$temp"; \
	test -s "$$temp"; \
	dest="$$BACKUP_DIR/backup_$$(date +%Y%m%d_%H%M%S_%N).sql"; \
	ln -- "$$temp" "$$dest"; \
	printf '%s\n' "$$dest"

backup-smoke:
	./scripts/smoke_backup_restore.sh

backup-full backup-db-files:
	@python3 scripts/full_backup.py backup

backup-scheduled:
	@python3 scripts/backup_scheduled.py

restore-full:
	@python3 scripts/full_backup.py restore

restore:
	@test -r "$$FILE" && test -s "$$FILE" || (echo "Укажите читаемый дамп в FILE=" >&2 && exit 1)
	@case "$$RESTORE_DB" in \
	  ""|*[!a-z0-9_]*) echo "Укажите новую базу в RESTORE_DB= (a-z, 0-9, _)" >&2; exit 1 ;; \
	esac
	@test "$${#RESTORE_DB}" -le 63 || (echo "Имя базы длиннее 63 символов" >&2 && exit 1)
	$(COMPOSE) exec -T db sh -ec '\
	  test "$$1" != "$$POSTGRES_DB" || { echo "Для восстановления нужна отдельная база" >&2; exit 1; }; \
	  createdb -U "$$POSTGRES_USER" -- "$$1"; \
	  exec psql -X -U "$$POSTGRES_USER" --dbname="$$1" --single-transaction --set=ON_ERROR_STOP=1 --file=- \
	' sh "$$RESTORE_DB" < "$$FILE"
	@printf 'Дамп восстановлен в базу %s\n' "$$RESTORE_DB"

.PHONY: monitor check-prod
monitor:
	@python3 scripts/monitor.py

check-prod:
	@python3 scripts/monitor.py --deep

.PHONY: install-ops
install-ops: check-prod
	@python3 scripts/install_cron.py
