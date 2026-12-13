# Эксплуатация

Краткая инструкция для человека без разработчика. Бэкапы: `make backup` / `make restore`,
обёртка с ротацией — `./scripts/backup.sh`. Smoke без restore: `make backup-smoke`.

## Сеть и HTTPS

Развёртывание рассчитано на **локальную сеть сервис-центра** (один сервер, до 5 рабочих мест).
Nginx слушает только **HTTP :80** — это осознанное решение для LAN:

- cookies сессии с `Secure=false` допустимы в закрытой сети
  ([docs/05-api-conventions.md](05-api-conventions.md));
- интернет для работы системы не требуется.

**Когда HTTP в LAN достаточно:** сервер и клиенты только внутри офисной сети, без проброса
портов наружу, без удалённого доступа через интернет.

**Когда нужен HTTPS (или VPN):** доступ извне, гости Wi‑Fi без изоляции, требования ИБ.
В объёме текущего проекта HTTPS/внешний доступ **не настроены** ([plans/15-hardening.md](../plans/15-hardening.md),
«Вне объёма»). Оператор добавляет TLS-терминацию (отдельный reverse proxy / сертификаты)
или закрывает доступ VPN — без смены доменной модели приложения.

Мониторинг (Prometheus, Sentry и т.п.) также вне объёма: достаточно логов Docker и регулярных
бэкапов.

## Пользователи (до 5)

Расчётная нагрузка — **2–5 сотрудников**. Роли (группы Django):

| Код | Имя |
|-----|-----|
| `admin` | Администратор |
| `receptionist` | Приёмщик |
| `technician` | Мастер |
| `storekeeper` | Кладовщик |

Первого администратора создаёт команда `create_admin` (см. ниже). Остальных пользователей
создаёт администратор в UI. Матрица прав: [docs/11-permissions.md](11-permissions.md).
Роль «Руководитель» в системе не предусмотрена.

## Ежедневный бэкап (cron, ротация 30 дней)

Предпочтительно вызывать обёртку (создаёт дамп и удаляет только `backup_*.sql` старше 30 дней):

```bash
./scripts/backup.sh
```

Пример crontab: [scripts/backup.cron.example](../scripts/backup.cron.example).

```cron
# Каждый день в 03:15 — дамп PostgreSQL и ротация backup_*.sql старше 30 дней.
15 3 * * * cd /opt/service-center && ./scripts/backup.sh >> /var/log/service-center-backup.log 2>&1
```

Эквивалент вручную через Make:

```cron
15 3 * * * cd /opt/service-center && make backup && find backups -maxdepth 1 -name 'backup_*.sql' -mtime +30 -delete
```

Каталог `backups/` создаётся скриптом / `make backup`. Дамп: `backups/backup_YYYYMMDD_HHMMSS_NNNNNNNNN.sql`.
Ротация **не удаляет** файлы с другими именами в `backups/`.

Проверка без полного restore (безопасно для CI/площадки):

```bash
make backup-smoke
# или: ./scripts/smoke_backup_restore.sh
```

Если Docker или контейнер `db` недоступны, smoke завершается с `SKIP` (код 0).

Восстановление из файла:

```bash
make restore FILE=backups/backup_YYYYMMDD_HHMMSS_NNNNNNNNN.sql RESTORE_DB=service_center_restored
```

Перед `restore` запустите `docker compose up -d db`. Укажите имя новой базы в
`RESTORE_DB`. Команда импортирует SQL-дамп одной транзакцией и останавливается на первой
ошибке SQL. При ошибке импорта созданная база остаётся пустой. Рабочая БД сохраняется.
Для повторной попытки укажите новое имя базы. Используйте дампы из доверенного источника.
После проверки восстановленной БД укажите её имя в `POSTGRES_DB`. В окно обслуживания
выполните `docker compose up -d --force-recreate db api nginx` с существующим томом PostgreSQL.
Так приложение и следующая резервная копия будут использовать восстановленную базу.
Smoke-проверка проверяет создание и заголовок дампа.

## Запуск с нуля

```bash
cp .env.example .env   # при необходимости поправить пароли и LABEL_PRINTER_DEVICE
docker compose up --build -d
make migrate
docker compose run --rm api python manage.py create_admin \
  --username admin --password 'change-me-now' --full-name 'Администратор'
```

Открыть http://localhost — вход под созданным администратором. Создать остальных пользователей
в UI (до 5 человек суммарно по штату).

Логи API структурные (ключ=значение). Уровень: переменная окружения `LOG_LEVEL`
(`DEBUG` / `INFO` / `WARNING` / `ERROR`). Отказы бизнес-правил пишутся в лог как
`business_rule_refusal` уровнем INFO без traceback.

## USB-принтер этикеток после reboot

Устройство задаётся в `.env`: `LABEL_PRINTER_DEVICE` (часто `/dev/usb/lp0`). Контейнер `api`
получает устройство через `devices` в Compose.

После **перезагрузки хоста** обязательно вручную:

1. Убедиться, что принтер включён и виден в системе: `ls -l /dev/usb/lp*` (или актуальный путь).
2. Сверить путь с `LABEL_PRINTER_DEVICE` в `.env`; при смене имени узла — поправить и
   `docker compose up -d` (пересоздать `api` при необходимости).
3. Проверить права записи: пользователь/группа, от которых пишет контейнер, должны иметь
   доступ к устройству (часто группа `lp` или udev-правило). Без этого задания уходят в
   `failed`.
4. В UI: журнал заданий печати → «Повторить» для `failed`; при необходимости калибровка
   (только admin).
5. Временно `/dev/null` — печать помечается failed без падения API.

Права на устройство после reboot **не автоматизированы** — только проверка на площадке.

## Восстановление при сбоях

### Упала база / контейнер db не стартует

1. `docker compose ps` и `docker compose logs db`.
2. Если том повреждён и есть свежий дамп: `docker compose up -d db`, затем
   `make restore FILE=backups/<последний>.sql RESTORE_DB=service_center_restored`.
   После проверки восстановленной базы обновить `POSTGRES_DB` и пересоздать `db`, `api` и `nginx` с существующим томом.
3. Если дампа нет — только ручное восстановление с носителя; без дампа данные не вернуть.

### Кончилось место на диске

1. `df -h`, очистить старые логи Docker (`docker system df`) и дампы старше срока ротации.
2. Удалить вручную: `find backups -maxdepth 1 -name 'backup_*.sql' -mtime +30 -delete`.
3. После освобождения места — `make backup` или `./scripts/backup.sh`, убедиться что новый
   файл появился.

### Сломался принтер этикеток

1. Проверить кабель USB, питание, путь `LABEL_PRINTER_DEVICE` (см. раздел про reboot выше).
2. В UI: журнал заданий печати → «Повторить» для `failed`.
3. Временно `/dev/null` — API не падает, задания `failed`.
