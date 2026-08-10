.PHONY: up up-dev down build migrate makemigrations superuser shell lint test api-types backup restore backup-smoke install-dev

COMPOSE = docker compose
COMPOSE_DEV = docker compose -f docker-compose.dev.yml
BACKUP_DIR = backups
BACKEND_VENV = backend/.venv
BACKEND_PIP = $(BACKEND_VENV)/bin/pip
BACKEND_RUFF = $(BACKEND_VENV)/bin/ruff
BACKEND_PYTEST = $(BACKEND_VENV)/bin/pytest

up:
	$(COMPOSE) up --build -d

up-dev:
	$(COMPOSE_DEV) up --build

down:
	$(COMPOSE) down
	-$(COMPOSE_DEV) down

build:
	$(COMPOSE) build

migrate:
	$(COMPOSE) run --rm api python manage.py migrate

makemigrations:
	$(COMPOSE) run --rm api python manage.py makemigrations

superuser:
	$(COMPOSE) run --rm api python manage.py createsuperuser

shell:
	$(COMPOSE) run --rm api python manage.py shell

install-dev:
	python3 -m venv $(BACKEND_VENV)
	$(BACKEND_PIP) install -U pip
	$(BACKEND_PIP) install -e "./backend[dev]"
	cd frontend && npm install

lint:
	@test -x $(BACKEND_RUFF) || (echo "Нет backend/.venv. Выполните: make install-dev" && exit 1)
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd frontend && npm run lint

test:
	@test -x $(BACKEND_PYTEST) || (echo "Нет backend/.venv. Выполните: make install-dev" && exit 1)
	cd backend && .venv/bin/pytest $(ARGS)

api-types:
	cd frontend && npm run api-types

backup:
	mkdir -p $(BACKUP_DIR)
	$(COMPOSE) exec -T db pg_dump -U $${POSTGRES_USER:-service_center} $${POSTGRES_DB:-service_center} \
		> $(BACKUP_DIR)/backup_$$(date +%Y%m%d_%H%M%S).sql
	@echo "Backup saved to $(BACKUP_DIR)/"

backup-smoke:
	./scripts/smoke_backup_restore.sh

restore:
	@test -n "$(FILE)" || (echo "Usage: make restore FILE=backups/backup_YYYYMMDD_HHMMSS.sql" && exit 1)
	$(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-service_center} -d postgres \
		-c "DROP DATABASE IF EXISTS $${POSTGRES_DB:-service_center} WITH (FORCE);"
	$(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-service_center} -d postgres \
		-c "CREATE DATABASE $${POSTGRES_DB:-service_center} OWNER $${POSTGRES_USER:-service_center};"
	$(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-service_center} $${POSTGRES_DB:-service_center} < $(FILE)
	@echo "Restored from $(FILE)"
