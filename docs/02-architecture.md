# Архитектура

## Общая схема

```mermaid
flowchart LR
    Browser["Браузер сотрудника"] --> Nginx
    Scanner["Сканер штрихкодов"] --> Browser
    Nginx -->|"статика React"| Browser
    Nginx -->|"/api, /media"| Api["Django REST Framework"]
    Api --> Db[("PostgreSQL 16")]
    Api -->|"PDF"| Nginx
    Api -->|"TSPL в /dev/usb/lp0"| Printer["GP-1224T"]
```

Всё работает на одном сервере в локальной сети сервис-центра. Внешнего доступа нет,
поэтому HTTPS и защита от интернета не требуются, но авторизация обязательна.

## Слои бэкенда

Каждое приложение Django устроено одинаково, обязанности не смешиваются:

- `models.py` — только структура данных, валидация полей и простые вычисляемые свойства.
  Никаких операций со складом, кассой и статусами.
- `services/` — вся бизнес-логика. Функции принимают явные аргументы и пользователя,
  выполняют проверки бизнес-правил, пишут движения и возвращают результат.
  Только здесь допустимы `transaction.atomic()` и `select_for_update()`.
- `serializers.py` — преобразование данных и валидация формы запроса. Логику не содержат.
- `views.py` — разбор запроса, вызов сервиса, формирование ответа. Толстых вьюх быть не должно.
- `permissions.py` — проверки доступа по ролям.
- `selectors.py` — запросы на чтение и агрегации для списков и отчётов.

Правило: если действие меняет остатки, деньги или статус, оно обязано проходить через сервис.
Вьюха или сериализатор, напрямую создающий `StockMovement`, — ошибка.

## Приложения

- `accounts` — пользователи, роли, аутентификация.
- `clients` — клиенты, их склады и объекты, оборудование.
- `warehouse` — номенклатура, партии, склады, движения, остатки, инвентаризация.
- `trade` — закупки, продажи, разборка доноров.
- `orders` — заказ-наряды, статусы, работы, расход запчастей.
- `loaners` — подменный фонд, выдачи, возвраты, обмены.
- `finance` — оплаты, касса, залоги, финансовые отчёты.
- `printing` — штрихкоды, шаблоны этикеток, TSPL, задания печати.
- `documents` — печатные формы PDF.
- `reports` — сводные отчёты и выгрузки в Excel.

## Зависимости между приложениями

Граф ниже — **write-зависимости** (кто вызывает чьи сервисы записи). Обратные
write-зависимости запрещены: `warehouse` не знает про `orders`, а `orders` вызывает
сервисы `warehouse`. Если возникает нужда в обратной связи при записи, она решается
передачей `document_ref` строкой `kind:id` (AR-26), а не импортом сервиса.

**Чтение** моделями через `selectors.py` (в т.ч. `documents`, `reports`) обратным ребром
графа не считается (AR-03).

```mermaid
flowchart TD
    accounts --> clients
    accounts --> warehouse
    clients --> orders
    warehouse --> trade
    warehouse --> orders
    warehouse --> loaners
    orders --> loaners
    orders --> finance
    trade --> finance
    loaners --> finance
    orders --> documents
    warehouse --> printing
    orders --> printing
    finance --> reports
    trade --> reports
```

## Структура каталогов

```
service-center/
  docker-compose.yml
  docker-compose.dev.yml
  Makefile
  .env.example
  backend/
    Dockerfile
    pyproject.toml
    manage.py
    config/
      settings/base.py, dev.py, prod.py
      urls.py, asgi.py, wsgi.py
    apps/
      common/         exceptions, permissions, pagination, abstract models
      accounts/ clients/ warehouse/ trade/ orders/
      loaners/ finance/ printing/ documents/ reports/
    tests/
      conftest.py, factories/, test_<app>_<theme>.py
  frontend/
    Dockerfile
    package.json, tsconfig.json, vite.config.ts
    src/
      main.tsx, App.tsx
      api/            client.ts, generated/, hooks/
      components/     DataTable, MoneyInput, StatusTag, LotPicker, ScannerListener
      layout/         AppLayout, Menu, RoleGate
      pages/          orders/ clients/ warehouse/ trade/ loaners/ finance/ reports/
      lib/            money.ts, format.ts, permissions.ts
  nginx/default.conf
  docs/
  plans/
```

## Конфигурация

Настройки читаются из переменных окружения через `django-environ`, файл `.env` не коммитится,
`.env.example` содержит полный список с безопасными значениями по умолчанию.

Обязательные переменные: `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `DATABASE_URL`,
`LABEL_PRINTER_DEVICE`, `COMPANY_NAME`, `COMPANY_PHONE`, `COMPANY_ADDRESS`,
`TIME_ZONE` (отображение дат; в базе хранение UTC, AR-20).

## Развёртывание

Четыре сервиса в `docker-compose.yml`:

- `db` — `postgres:16` с именованным томом `pgdata`.
- `api` — Django под gunicorn, устройство принтера проброшено через `devices`,
  контейнер добавлен в группу `lp`.
- `web` — сборка фронтенда, отдаёт готовую статику в общий том.
- `nginx` — раздаёт статику и проксирует `/api` и `/media` на `api`.

Файл `docker-compose.dev.yml` заменяет `web` на Vite dev-server с горячей перезагрузкой,
а `api` запускает через `runserver`.

Бэкапы: цель `make backup` делает `pg_dump` в каталог `backups/` с датой в имени,
`make restore FILE=...` восстанавливает. Расписание настраивается в cron на хосте.
