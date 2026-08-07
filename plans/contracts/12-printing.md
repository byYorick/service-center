# Контракт слоя 12 — Этикетки и сканер

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Списки: `page`, `page_size` (по умолчанию 25, максимум 200),
`ordering`, фильтры. Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть):

- `apps.printing.services.barcode` — `encode`, `decode`, `resolve`, `assign_if_empty`,
  `code128c_modules`
- `apps.printing.services.labels` — `LABEL_LAYOUTS`, `render`
- `apps.printing.services.tspl` — `build`, `send`, `gap_detect`, `self_test`
- `apps.printing.services.jobs` — `print_label`, `print_batch`, `retry_job`

Печать синхронная, без очередей. Устройство — `LABEL_PRINTER_DEVICE`, таймаут —
`LABEL_PRINTER_TIMEOUT`. `/dev/null` и отсутствующий путь — режим заглушки: `PrintJob`
со статусом `failed` и текстом причины (BR-42), приложение не падает.

Штрихкоды (BR-43): только цифры, префикс типа + id с шириной 11:
`1` заказ, `2` партия, `3` подменная единица, `4` склад.
Заполняются при создании объекта; data-миграция проставляет существующим.

`object_ref` задания: `{template}:{id}` (`order:12`, `lot:5`, …).

Полный UI этикеток и `ScannerListener` — уровень API∥фронт; здесь контракт API.

`POST /purchases/{id}/print-labels` (контракт 05) делегирует в `print_batch` по лотам
проведённой закупки.

---

## Перечисления

`label_template`: `order`, `lot`, `loaner_item`, `warehouse`

`print_job_status`: `queued`, `printed`, `failed`

`scan_object_type`: `order`, `lot`, `loaner_item`, `warehouse` — совпадает с template

---

## Права

| Действие | Право (ориентир) |
| --- | --- |
| Печать этикетки / пачки / preview | аутентифицированный; роли с доступом к объекту |
| Журнал заданий / retry | аутентифицированный; admin видит все, остальные — свои |
| gap-detect / self-test | только admin |
| Сканирование `GET /scan/{code}` | аутентифицированный |

Точные codename — при реализации API; при необходимости data-миграция групп.

---

## Эндпоинты

### POST /api/v1/labels/print

Назначение: печать одной этикетки  
Право: аутентифицированный с доступом к объекту

Тело:
| Поле | Тип | Описание |
| --- | --- | --- |
| template | string | label_template |
| object_id | int | |
| copies | int | по умолчанию 1, 1…100 |

Ответ 201 — `PrintJob`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| template | string | |
| object_ref | string | |
| payload_size | int | |
| copies | int | |
| status | string | print_job_status |
| error | string | пусто при успехе |
| user | int\|null | |
| created_at | datetime | |
| updated_at | datetime | |

Неуспех устройства → 201 с `status=failed` и текстом в `error` (BR-42), не 5xx.

Ошибки:
| code | Когда |
| --- | --- |
| `invalid_label_template` | неизвестный template |
| `template_object_mismatch` | шаблон не совпадает с типом объекта |
| `unknown_barcode` | объект не найден |
| `invalid_copies` | copies вне диапазона |

---

### POST /api/v1/labels/print-batch

Назначение: печать пачкой (все позиции закупки и т.п.)  
Право: как print

Тело:
```json
{
  "items": [
    {"template": "lot", "object_id": 12, "copies": 1},
    {"template": "lot", "object_id": 13, "copies": 2}
  ]
}
```

Ответ 201: `{count, results: [PrintJob, ...]}` — по одному заданию на элемент,
в том же порядке. Частичный отказ устройства не откатывает уже созданные задания.

---

### GET /api/v1/labels/preview

Назначение: PNG-предпросмотр без расхода этикеток  
Право: как print

Query: `template`, `object_id`

Ответ 200: `image/png`, `Content-Disposition: inline`.

---

### GET /api/v1/print-jobs/

Назначение: журнал заданий печати  
Право: аутентифицированный

Query: `page`, `page_size`, `ordering` (`created_at`, `-created_at`),
`status`, `date_from`, `date_to` (по `created_at`), `template`

Ответ 200 — элемент `results`: как PrintJob выше.

---

### POST /api/v1/print-jobs/{id}/retry

Назначение: повтор неудачного задания (BR-42)  
Право: владелец задания или admin

Ответ 200 — обновлённый PrintJob. Печатает то же `template`/`object_ref`/`copies`
(объект перечитывается и этикетка перерисовывается).

Ошибки:
| code | Когда |
| --- | --- |
| `unknown_barcode` | объект удалён / не найден |

---

### POST /api/v1/printer/gap-detect

Назначение: калибровка датчика зазора после смены рулона  
Право: admin

Ответ 200: `{"ok": true}` или `{"ok": false, "detail": "..."}` без исключения наружу.

---

### POST /api/v1/printer/self-test

Назначение: проверка связи с принтером  
Право: admin

Ответ 200: как gap-detect.

---

### GET /api/v1/scan/{code}

Назначение: разбор штрихкода для перехода / заполнения поля  
Право: аутентифицированный

Ответ 200:
```json
{
  "type": "order",
  "id": 147,
  "title": "2026-00147",
  "url": "/orders/147",
  "barcode": "1000000000147"
}
```

`title` / `url` по типу:

| type | title | url |
| --- | --- | --- |
| order | номер заказа | `/orders/{id}` |
| lot | артикул + barcode | `/stock/lots/{id}` |
| loaner_item | inventory_no | `/loaners/{id}` |
| warehouse | code или name | `/warehouses/{id}` (или склад клиента в карточке) |

Ошибки:
| code | HTTP | Когда |
| --- | --- | --- |
| `unknown_barcode` | 404 | неизвестный префикс, нецифровой код, несуществующий id (BR-44) |

Сканирование не создаёт объектов.

---

## TODO(слой 12 API∥фронт)

- Вьюхи, urls, permissions, OpenAPI.
- Кнопки печати в карточках, print-batch на закупке, журнал, настройки принтера.
- `ScannerListener` по `docs/06-frontend-conventions.md`.
- Замена заглушки `POST /purchases/{id}/print-labels` на вызов `print_batch`.
