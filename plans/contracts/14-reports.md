# Контракт слоя 14 — Отчёты и дашборд

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`.

Селекторы (уже есть): `apps.reports.selectors` — только чтение (AR-13), агрегации в БД
(AR-11). Выгрузка Excel: `apps.reports.services.export.export_report_xlsx`.

Касса смены также доступна как `GET /api/v1/reports/cash-shift/` (слой 08).
Подмены на руках — дубль `GET /api/v1/reports/loaners-on-hand/` (слой 10); канонический
путь слоя 14 — `GET /api/v1/reports/loaners-on-hand` через общий reports view.

---

## Перечисления

`report_name` (сегмент URL):

| Имя | Содержание | `view_cost` (BR-39) |
| --- | --- | --- |
| `orders-by-status` | заказы по статусам | нет |
| `overdue-orders` | просроченные заказы | нет |
| `avg-repair-time` | средний срок ремонта по типу оборудования | нет |
| `technician-output` | выработка мастеров | нет |
| `loaners-on-hand` | подмены на руках | нет |
| `revenue` | выручка за период | нет (кассовая без залогов, BR-29) |
| `gross-margin` | валовая прибыль по направлениям | **да** |
| `cash` | касса за смену/период, залоги отдельно | нет |
| `purchase-expenses` | расходы на закупки | **да** |
| `stock-balances` | остатки и стоимость (давальческие отдельно) | **да** (поля стоимости) |
| `below-min-stock` | ниже min_stock | нет |
| `stale-lots` | залежавшиеся партии | **да** (`unit_cost`/`value`) |
| `parts-consumption` | расход ремонт vs продажа | нет |
| `client-stock` | остатки складов клиента | нет |
| `client-repair-history` | история ремонтов клиента | нет |
| `client-consignment` | ведомость давальческих | нет |

`margin_direction`: `works`, `parts_new`, `parts_used`, `exchange`, `sales`, `order_discounts`

`format`: omit / `json` (по умолчанию) | `xlsx`

---

## Права

| Действие | Право |
| --- | --- |
| Любой отчёт / dashboard | аутентифицированный |
| Отчёты с себестоимостью / маржой / стоимостью запаса | `warehouse.view_cost` (BR-39); роли admin, storekeeper |
| Без `view_cost` | HTTP 403, `code=permission_denied`, `rule=BR-39` |

Матрица имён: `apps.reports.selectors.REPORTS_REQUIRING_VIEW_COST` /
`report_requires_view_cost(name)`.

Для `stock-balances` / `stale-lots` без права API может отдать строки без полей
стоимости **или** 403 — зафиксировать во вьюхе один вариант: **403 на весь отчёт**
(проще и совпадает с чеклистом).

---

## Общие query-параметры

| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| date_from | date | нет | начало периода (включительно) |
| date_to | date | нет | конец периода (включительно) |
| format | string | нет | `xlsx` → Excel; иначе JSON |
| client | int | для клиентских | id клиента |
| warehouse | int | нет | id склада |
| days | int | нет | порог залежи, default 90 (`stale-lots`) |
| overdue | bool | нет | фильтр `loaners-on-hand` |
| device | int | нет | фильтр истории ремонтов |
| site | int | нет | объект эксплуатации клиента |

Период для заказов в финансовых отчётах определяется по `closed_at` выданных,
для продаж по `date`, для кассы по `created_at`. Продажи уменьшаются на сумму
проведённых возвратов в дату проводки возврата. Себестоимость возвращённых
позиций вычитается в дату документа возврата. Общая скидка выданного
заказ-наряда уменьшает выручку и показывается отдельной строкой маржи.

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| cash_revenue / revenue (касса) | Σ repair_revenue + sale_revenue (приход − расход), без залогов (BR-29) |
| deposits_* | отдельно от выручки (BR-28/29) |
| service_value | Σ (остаток партии × unit_cost) при owner IS NULL; давальческие не входят |
| total_margin | Σ margin по направлениям (= общая маржа периода) |
| tile.href | путь фильтра для перехода с плитки дашборда |

Фронтенд суммы, маржу и стоимость запаса не пересчитывает.

---

## Эндпоинты

### GET /api/v1/reports/dashboard

Назначение: один агрегат плиток главной  
Право: аутентифицированный

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| tiles | array | список плиток |
| tiles[].key | string | `orders_in_progress`, `orders_ready`, `orders_overdue`, `revenue_today`, `loaners_on_hand`, `below_min_stock` |
| tiles[].title | string | подпись по-русски |
| tiles[].value | string | число или `string(decimal)` для выручки |
| tiles[].href | string | путь UI с фильтром |
| orders_in_progress | int | дубль для удобства |
| orders_ready | int | |
| orders_overdue | int | |
| revenue_today | string(decimal) | кассовая выручка за сегодня (BR-29) |
| loaners_on_hand | int | |
| below_min_stock | int | |

---

### GET /api/v1/reports/{name}

Назначение: табличный / сводный отчёт  
Право: см. таблицу; `view_cost` для имён из BR-39

Query: общие параметры выше.

Ответ 200 JSON — объект с полями отчёта (ниже).  
Ответ 200 `format=xlsx` — `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`,
тело = файл; строки совпадают с JSON.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | unknown_report | | неизвестный `name` |
| 400 | client_required | | клиентский отчёт без `client` |
| 403 | permission_denied | BR-39 | нет `view_cost` на cost-отчёте |
| 401 | | | не аутентифицирован |

---

### Ответы по имени

#### `orders-by-status`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].status | string | OrderStatus |
| results[].orders_count | int | |
| results[].works_total | string(decimal) | |
| results[].parts_total | string(decimal) | свои запчасти |
| results[].amount_total | string(decimal) | works + parts |

#### `overdue-orders`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].order_id | int | |
| results[].number | string | |
| results[].status | string | |
| results[].client_id | int | |
| results[].client_name | string | |
| results[].technician_id | int\|null | |
| results[].promised_at | datetime | |
| results[].days_overdue | int | |

#### `avg-repair-time`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].device_kind | string | |
| results[].orders_count | int | |
| results[].avg_days | string(decimal) | |

#### `technician-output`

Период фильтрует работы по `order.closed_at` (как финансовые отчёты по ремонтам).
Без периода — все работы с исполнителем.

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].technician_id | int | |
| results[].technician_name | string | |
| results[].orders_count | int | |
| results[].works_total | string(decimal) | |
| results[].revenue_share | string(decimal) | доля 0..1 от суммы работ |

#### `loaners-on-hand`

| Поле | Тип | Описание |
| --- | --- | --- |
| deposits_total | string(decimal) | сумма залогов по выборке |
| results | array | |
| results[].issue_id | int | |
| results[].item_id | int | |
| results[].inventory_no | string | |
| results[].client_id | int | |
| results[].client_name | string | |
| results[].order_id | int | |
| results[].order_number | string | |
| results[].issued_at | datetime | |
| results[].due_date | date | |
| results[].deposit_amount | string(decimal) | |
| results[].overdue | bool | |

#### `revenue`

| Поле | Тип | Описание |
| --- | --- | --- |
| works | string(decimal) | |
| parts | string(decimal) | |
| exchange | string(decimal) | |
| sales | string(decimal) | |
| order_discounts | string(decimal) | Общая скидка выданных заказ-нарядов |
| document_total | string(decimal) | |
| cash_revenue | string(decimal) | BR-29 |
| cash_repair | string(decimal) | |
| cash_sale | string(decimal) | |

Залоги в `cash_revenue` не входят.

#### `gross-margin` (BR-39)

| Поле | Тип | Описание |
| --- | --- | --- |
| directions | array | |
| directions[].direction | string | margin_direction |
| directions[].revenue | string(decimal) | |
| directions[].cost | string(decimal) | |
| directions[].margin | string(decimal) | |
| total_revenue | string(decimal) | |
| total_cost | string(decimal) | |
| total_margin | string(decimal) | = Σ directions[].margin |

#### `cash` (BR-29)

| Поле | Тип | Описание |
| --- | --- | --- |
| revenue | string(decimal) | без залогов |
| revenue_by_kind | object | keys: repair_revenue, sale_revenue |
| revenue_by_method | object | cash/card/transfer |
| deposits_in | string(decimal) | |
| deposits_out | string(decimal) | |
| deposits_applied | string(decimal) | |
| deposits_on_hand | string(decimal) | текущий остаток обязательств |
| purchase_expenses | string(decimal) | |
| other_in | string(decimal) | |
| other_out | string(decimal) | |
| balance | string(decimal) | физический баланс кассы за период |

#### `purchase-expenses` (BR-39)

| Поле | Тип | Описание |
| --- | --- | --- |
| total | string(decimal) | |
| results | array | |
| results[].supplier_id | int | |
| results[].supplier_name | string | |
| results[].amount | string(decimal) | |

#### `stock-balances` (BR-39)

| Поле | Тип | Описание |
| --- | --- | --- |
| service_value_total | string(decimal) | без давальческих |
| consignment_quantity_total | string(decimal) | |
| results | array | |
| results[].warehouse_id | int | |
| results[].warehouse_name | string | |
| results[].warehouse_kind | string | |
| results[].quantity | string(decimal) | остаток сервиса |
| results[].service_value | string(decimal) | |
| results[].consignment_quantity | string(decimal) | |

#### `below-min-stock`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].part_id | int | |
| results[].article | string | |
| results[].name | string | |
| results[].quantity | string(decimal) | |
| results[].min_stock | string(decimal) | |
| results[].deficit | string(decimal) | |

#### `stale-lots` (BR-39)

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].lot_id | int | |
| results[].part_id | int | |
| results[].part_article | string | |
| results[].part_name | string | |
| results[].quantity | string(decimal) | |
| results[].unit_cost | string(decimal) | |
| results[].value | string(decimal) | |
| results[].last_movement_at | datetime | |
| results[].days_idle | int | |

#### `parts-consumption`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].part_id | int | |
| results[].article | string | |
| results[].name | string | |
| results[].repair_qty | string(decimal) | |
| results[].sale_qty | string(decimal) | |
| results[].total_qty | string(decimal) | |

#### `client-stock`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].lot | int | |
| results[].warehouse_id | int | |
| results[].warehouse_name | string | |
| results[].warehouse_kind | string | |
| results[].part_id | int | |
| results[].part_article | string | |
| results[].part_name | string | |
| results[].quantity | string(decimal) | |

#### `client-repair-history`

| Поле | Тип | Описание |
| --- | --- | --- |
| results | array | |
| results[].order_id | int | |
| results[].number | string | |
| results[].status | string | |
| results[].device_id | int | |
| results[].device_label | string | |
| results[].accepted_at | datetime | |
| results[].closed_at | datetime\|null | |
| results[].site_id | int\|null | |
| results[].site_name | string\|null | |

#### `client-consignment`

Структура как `warehouse.selectors.client_consignment_report` (слой 07):
`opening_balance`, `receipts`, `taken_for_repair`, `issued_to_orders`, `returned`,
`closing_balance`, `movements_sum`, `lines[]`.

---

## Селекторы бэкенда (для API)

| name | функция |
| --- | --- |
| orders-by-status | `orders_by_status` |
| overdue-orders | `overdue_orders` |
| avg-repair-time | `avg_repair_time` |
| technician-output | `technician_output` |
| loaners-on-hand | `loaners_on_hand` |
| revenue | `revenue` |
| gross-margin | `gross_margin` |
| cash | `cash_report` |
| purchase-expenses | `purchase_expenses` |
| stock-balances | `stock_balances` |
| below-min-stock | `below_min_stock` |
| stale-lots | `stale_lots` |
| parts-consumption | `parts_consumption` |
| client-stock | `client_stock` |
| client-repair-history | `client_repair_history` |
| client-consignment | `client_consignment_statement` |
| dashboard | `dashboard` |

`format=xlsx` → `apps.reports.services.export.export_report_xlsx`.

---

## TODO(слой 14 API)

- ViewSet / APIView на `reports/<name>` и `reports/dashboard`
- Сериализация Decimal → строка
- Проверка `view_cost` (BR-39) → 403
- Content-Disposition для xlsx
- Пагинация длинных списков (overdue, client-repair-history) — по решению API

## TODO(слой 14 фронт)

- Дашборд с переходами по `tiles[].href`
- Страница отчётов: период, таблицы, Excel
- Скрытие cost-блоков без права (кнопки; правда — сервер)
