# Слой 01 — Инфраструктура

## Цель

Пустой, но полностью рабочий каркас: Docker Compose поднимает базу, Django и фронтенд,
открывается страница-заглушка через nginx, работают линт, тесты и миграции.

## Предпосылки

Нет. Это первый слой.

## Уровень 1: репозиторий и конфигурация

- `.gitignore` для Python, Node, Docker, `.env`, `backups/`.
- `.env.example` со всеми переменными из `docs/02-architecture.md` и безопасными значениями.
- `Makefile` с целями: `up`, `up-dev`, `down`, `build`, `migrate`, `makemigrations`,
  `superuser`, `shell`, `lint`, `test`, `api-types`, `backup`, `restore`.
- `backend/pyproject.toml`: зависимости и настройки `ruff` (длина строки 100) и `pytest`.
- Линтеры настраиваются так, чтобы механически ловить нарушения из `docs/10-code-style.md`:
  в `ruff` — запрет `print`, изменяемые значения по умолчанию, неиспользуемые имена, импорты;
  в `eslint` — `no-explicit-any`, `no-restricted-imports` для axios вне `src/api`,
  `no-restricted-syntax` для `Number()` над денежными полями. Правило, которое можно проверить
  машиной, не должно проверяться человеком на ревью.

Зависимости бэкенда: `django~=5.1`, `djangorestframework`, `djangorestframework-simplejwt`,
`django-filter`, `drf-spectacular`, `psycopg[binary]`, `django-environ`, `gunicorn`,
`weasyprint`, `pillow`, `python-barcode`, `openpyxl`.
Для разработки: `pytest`, `pytest-django`, `pytest-cov`, `factory-boy`, `ruff`.

## Уровень 2: бэкенд

- `config/settings/base.py` с чтением окружения, `dev.py` и `prod.py` поверх него.
- Приложения из `docs/02-architecture.md` созданы как пустые пакеты Django с `apps.py`,
  каталогами `services/`, `migrations/` и подключены в `INSTALLED_APPS`.
- Настроены DRF (пагинация 25, максимум 200, фильтры, обработчик исключений-заглушка),
  `drf-spectacular`, часовой пояс организации, русская локаль, `DECIMAL_SEPARATOR`.
- `apps/common/exceptions.py`: `BusinessRuleViolation` с `code` и `rule`, обработчик,
  приводящий ошибки к формату из `docs/05-api-conventions.md`.
- `apps/common/models.py`: абстрактные `TimeStampedModel` и `DocumentModel`
  (дата, автор, комментарий), от них наследуются документы в следующих слоях.
- Эндпоинт `GET /api/v1/health` возвращает статус и доступность базы.

## Уровень 3: фронтенд

- Vite + React + TypeScript в строгом режиме, ESLint и Prettier.
- Ant Design с `ConfigProvider locale={ruRU}`, базовая тема.
- TanStack Query с провайдером, axios-клиент из `docs/06-frontend-conventions.md`
  (без логики refresh — она появится в слое 02).
- Заглушка главной страницы, показывающая ответ `/api/v1/health`,
  чтобы связка фронт-nginx-бэкенд проверялась одним взглядом.
- Скрипт генерации типов из OpenAPI, вызываемый целью `make api-types`.

## Уровень 4: контейнеры

- `backend/Dockerfile`: `python:3.12-slim`, системные библиотеки WeasyPrint и шрифт DejaVu
  (список в `docs/07-printing.md`), непривилегированный пользователь, gunicorn.
- `frontend/Dockerfile`: multi-stage, `node:20` собирает статику, результат копируется в том.
- `nginx/default.conf`: статика фронтенда, проксирование `/api` и `/media`,
  ограничение размера тела запроса, отдача `index.html` для клиентских маршрутов.
- `docker-compose.yml`: `db`, `api`, `web`, `nginx`, том `pgdata`, healthcheck у базы,
  зависимость `api` от здоровой базы, проброс устройства принтера согласно `docs/07-printing.md`.
- `docker-compose.dev.yml`: Vite dev-server, `runserver`, монтирование исходников.

## Уровень 5: проверка

- `make test` выполняет один тест, проверяющий доступность `/api/v1/health`.
- `make lint` проходит по бэкенду и фронтенду.

## Критерии приёмки

- [x] `docker compose up --build` на чистой машине поднимает все четыре сервиса.
- [x] Страница по адресу сервера открывается и показывает результат `/api/v1/health`.
- [x] `make migrate` применяет миграции к пустой базе без ошибок.
- [x] `make lint` и `make test` завершаются успешно.
- [x] `docker compose -f docker-compose.dev.yml up` даёт горячую перезагрузку фронтенда.
- [x] `make backup` создаёт дамп, `make restore` его разворачивает.
- [x] `.env.example` содержит все используемые переменные, `.env` не в репозитории.

## Вне объёма

Модели предметной области, аутентификация, интерфейсные экраны, печать.
Приложения создаются пустыми — наполнение идёт в своих слоях.
