# Service Center

Система для одной мастерской с 2–5 сотрудниками. В ней ведут ремонт от приёмки
до выдачи, учитывают запчасти и подменное оборудование, оформляют закупки, продажи,
платежи и возвраты. Система печатает документы и этикетки.

| Задача | Где искать |
|---|---|
| Обновить установленную версию Windows из Git | [Обновление и резервная копия](windows-update/README.md) |
| Завести деталь, рассчитать наценку и напечатать этикетку | [Карточка и справочник радиокомпонентов](docs/windows-electronics.md) |
| Установить на один компьютер Windows без Docker | [Установка и запуск](WINDOWS.md) |
| Оформить ремонт, принять оплату, выдать оборудование | [Руководство сотрудника](docs/12-user-guide.md) |
| Назначить роль и проверить доступ | [Матрица прав](docs/11-permissions.md) |
| Подготовить сервер, HTTPS, принтер или резервную копию | [Эксплуатация](docs/13-operations.md) |
| Подключить оповещения и резервное копирование | [Подготовка к запуску](docs/13-operations.md#контроль-перед-запуском) |
| Обновить действующий сервер | [Обновление и откат](docs/13-operations.md#обновление) |
| Проверить запуск в мастерской | [Пилот](plans/24-pilot.md) |

## Первый запуск

На новом сервере с Docker Compose v2, Make и Python 3 выполните из корня проекта
в интерактивном терминале одну команду.

```bash
make first-start
```

Команда создаёт закрытый файл `.env` со случайными ключом Django и паролем БД,
собирает и запускает контейнеры, применяет миграции и дважды запрашивает пароль
для пользователя `admin`. Откройте [http://localhost](http://localhost).
Проверить API и связь с базой можно по адресу [/api/v1/health/](http://localhost/api/v1/health/).
Сохраните `.env` отдельно от исходного кода. По умолчанию принтер работает в режиме
заглушки. Для доступа с рабочих мест добавьте в `ALLOWED_HOSTS` имя или IP сервера
и примените настройки командой `docker compose up -d`.

Если `.env` уже существует, `make first-start` остановится. После прерванной первой
установки со своим `.env` продолжите следующими командами. Для ручной настройки
новой установки файл можно предварительно создать через `make init-env`.

```bash
docker compose up --build -d --wait
docker compose exec api python manage.py migrate --noinput
docker compose exec api python manage.py create_admin --username admin --new-only
```

## Разработка

Для локальной разработки с горячей перезагрузкой используйте `make up-dev`
с подготовленным `.env`. Интерфейс работает на порту 5173, Django на 8000.
Для принтера без физического подключения оставьте `LABEL_PRINTER_DEVICE=/dev/null`.

Проверки на хосте используют Python 3.12, Node.js 20, Make и `pdftotext` из
`poppler-utils`. Укажите `SECRET_KEY` и `DATABASE_URL` в окружении или `.env`.
Для проверки блокировок задайте `TEST_DATABASE_URL` отдельного PostgreSQL.
По умолчанию тесты используют SQLite.

```bash
make install-dev
make lint
make test
make api-types
npm run build --prefix frontend
```

Команда `make api-types` проверяет OpenAPI и обновляет типы клиента без запуска сервера.
[Инструкция по тестированию](docs/08-testing.md) описывает проверки на PostgreSQL и в Chromium.

## Справочник разработчика

- [Архитектура и границы модулей](docs/02-architecture.md) · [Архитектурные правила](docs/09-architecture-rules.md)
- [Термины](docs/01-glossary.md) · [Модель данных](docs/03-domain-model.md) · [Бизнес-правила](docs/04-business-rules.md)
- [API](docs/05-api-conventions.md) · [Фронтенд](docs/06-frontend-conventions.md) · [Печать](docs/07-printing.md)
- [Стиль кода](docs/10-code-style.md) · [Правила для агентов](AGENTS.md) · [Открытые задачи](plans/00-roadmap.md)
