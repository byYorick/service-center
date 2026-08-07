# Эксплуатация

Краткая инструкция для человека без разработчика. Бэкапы: `make backup` / `make restore`.

## Ежедневный бэкап (cron, ротация 30 дней)

```cron
# Каждый день в 03:15 — дамп PostgreSQL и удаление файлов старше 30 дней.
15 3 * * * cd /opt/service-center && make backup && find backups -name 'backup_*.sql' -mtime +30 -delete
```

Каталог `backups/` создаётся `make backup`. Дамп: `backups/backup_YYYYMMDD_HHMMSS.sql`.

Восстановление из файла:

```bash
make restore FILE=backups/backup_YYYYMMDD_HHMMSS.sql
```

Перед `restore` контейнеры Compose должны быть запущены (`make up`). Операция пересоздаёт БД
и затирает текущие данные.

## Запуск с нуля

```bash
cp .env.example .env   # при необходимости поправить пароли и LABEL_PRINTER_DEVICE
docker compose down -v
docker compose up --build -d
make migrate
docker compose run --rm api python manage.py create_admin \
  --username admin --password 'change-me-now' --full-name 'Администратор'
```

Открыть http://localhost — вход под созданным администратором.

Логи API структурные (ключ=значение). Уровень: переменная окружения `LOG_LEVEL`
(`DEBUG` / `INFO` / `WARNING` / `ERROR`). Отказы бизнес-правил пишутся в лог как
`business_rule_refusal` уровнем INFO без traceback.

## Восстановление при сбоях

### Упала база / контейнер db не стартует

1. `docker compose ps` и `docker compose logs db`.
2. Если том повреждён и есть свежий дамп: `docker compose up -d db`, затем
   `make restore FILE=backups/<последний>.sql`, перезапустить `api` / `nginx`.
3. Если дампа нет — только ручное восстановление с носителя; без дампа данные не вернуть.

### Кончилось место на диске

1. `df -h`, очистить старые логи Docker (`docker system df`) и дампы старше срока ротации.
2. Удалить вручную: `find backups -name 'backup_*.sql' -mtime +30 -delete`.
3. После освобождения места — `make backup`, убедиться что новый файл появился.

### Сломался принтер этикеток

1. В `.env`: `LABEL_PRINTER_DEVICE` указывает на устройство (часто `/dev/usb/lp0`).
2. После перезагрузки хоста проверить права: пользователь контейнера/хоста должен писать
   в устройство (группа `lp` или udev-правило). Это проверяется человеком на железе.
3. В UI: журнал заданий печати → «Повторить» для `failed`.
4. Временно можно указать `/dev/null` — печать помечается failed без падения API.

Права на устройство принтера после reboot хоста **требуют ручной проверки** на площадке.
