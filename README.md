# Service Center

Учётная система сервис-центра по ремонту оборудования: приём в ремонт, заказ-наряды со статусами,
партионный склад новых и Б/У запчастей, закупки и продажи, подменный фонд с залогами и обменом,
давальческие запчасти на складах клиентов, касса, печать документов и этикеток со штрихкодами.

**Статус:** слои 01–15 реализованы ([plans/00-roadmap.md](plans/00-roadmap.md)). Система готова
к развёртыванию в локальной сети сервис-центра. Доработки без смены доменной модели —
по аудиту и эксплуатации; новые сущности вне словаря не добавляются.

## Стек

- Backend: Python 3.12, Django 5, Django REST Framework, PostgreSQL 16
- Frontend: React 18, TypeScript, Vite, Ant Design 5, TanStack Query
- Печать: WeasyPrint для документов, TSPL для этикеток на Gprinter GP-1224T
- Развёртывание: Docker Compose в локальной сети сервис-центра (HTTP :80)

## Быстрый старт (production-like)

```bash
cp .env.example .env   # пароли, SECRET_KEY, LABEL_PRINTER_DEVICE
make up                # docker compose up --build -d
make migrate
docker compose run --rm api python manage.py create_admin \
  --username admin --password 'change-me-now' --full-name 'Администратор'
# открыть http://localhost — страница входа
```

Разработка с hot reload:

```bash
make up-dev   # Vite (:5173) + runserver (:8000)
```

Если принтера нет, в `.env` укажите существующее устройство, например
`LABEL_PRINTER_DEVICE=/dev/null`.

### Бэкап и восстановление

```bash
make backup                          # дамп в backups/backup_YYYYMMDD_HHMMSS.sql
./scripts/backup.sh                  # то же + ротация старше 30 дней
make restore FILE=backups/….sql RESTORE_DB=service_center_restored
make backup-smoke                    # проверка: дамп создаётся и похож на pg_dump
```

Для согласованного бэкапа БД и медиа используйте `make backup-full` в окно обслуживания.
Инструкция описывает проверку комплекта, изолированное восстановление и включение HTTPS.

Пример cron: [scripts/backup.cron.example](scripts/backup.cron.example).
Подробности: [docs/13-operations.md](docs/13-operations.md).

### Роли

| Код | Имя |
|-----|-----|
| `admin` | Администратор |
| `receptionist` | Приёмщик |
| `technician` | Мастер |
| `storekeeper` | Кладовщик |

Матрица прав: [docs/11-permissions.md](docs/11-permissions.md). Пользователей создаёт
администратор в UI (раздел пользователей). Расчётная нагрузка — до 5 сотрудников.

### Локальные lint и test

`make lint` и `make test` используют бинарники из `backend/.venv`, а не системный PATH.

```bash
make install-dev
make lint
make test
```

## Документация

Читать в порядке нумерации в [docs/](docs/):

| Файл | Содержание |
|------|------------|
| [01-glossary.md](docs/01-glossary.md) | Термины предметной области |
| [02-architecture.md](docs/02-architecture.md) | Общая архитектура |
| [03-domain-model.md](docs/03-domain-model.md) | Модель данных |
| [04-business-rules.md](docs/04-business-rules.md) | Бизнес-правила (BR-NN) |
| [05-api-conventions.md](docs/05-api-conventions.md) | Конвенции API |
| [06-frontend-conventions.md](docs/06-frontend-conventions.md) | Конвенции фронтенда |
| [07-printing.md](docs/07-printing.md) | Печать этикеток и документов |
| [08-testing.md](docs/08-testing.md) | Тестирование |
| [09-architecture-rules.md](docs/09-architecture-rules.md) | Архитектурные ограничения (AR-NN) |
| [10-code-style.md](docs/10-code-style.md) | Стиль кода (CS-NN) |
| [11-permissions.md](docs/11-permissions.md) | Матрица прав |
| [12-user-guide.md](docs/12-user-guide.md) | Руководство пользователя |
| [13-operations.md](docs/13-operations.md) | Эксплуатация: бэкапы, сбои, HTTPS, принтер |

Для агентов: [AGENTS.md](AGENTS.md), слои в [plans/](plans/), контракты API в
[plans/contracts/](plans/contracts/).

Актуальный статус проверок и работ перед пилотом приведён в [журнале доводки 2.0](plans/2.0-completion.md).
Сценарии для сотрудников и эксплуатационной приёмки описаны в [руководстве](docs/12-user-guide.md)
и [плане пилота](plans/24-pilot.md).

## Карта репозитория

- `docs/` — как система устроена
- `plans/` — слои реализации и статусы
- `backend/`, `frontend/`, `nginx/` — приложение и прокси
- `scripts/` — бэкап, cron-пример, smoke бэкапа
- `.cursor/rules/` — правила Cursor по типу файла

## Три системы нумерации

- **BR-NN** — бизнес-правила ([docs/04-business-rules.md](docs/04-business-rules.md))
- **AR-NN** — архитектурные ограничения ([docs/09-architecture-rules.md](docs/09-architecture-rules.md))
- **CS-NN** — стиль кода ([docs/10-code-style.md](docs/10-code-style.md))

## Условия эксплуатации

- Один сервис-центр, до 5 сотрудников, работа по локальной сети.
- Сервер с Docker в сервис-центре; к нему по USB подключён принтер этикеток.
- Интернет для работы системы не требуется: зависимости фронтенда собираются в образ.
- HTTP в LAN — осознанное решение; HTTPS нужен при доступе извне (см. operations).
