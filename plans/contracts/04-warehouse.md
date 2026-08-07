# Контракт слоя 04 — Партионный склад

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.warehouse.services.stock`,
`apps.warehouse.services.inventory`, селекторы `apps.warehouse.selectors`
(`lot_balance`, `stock_by_part`, `stock_value`, `movement_history`).

Движения создаются только через `stock.py` (AR-02). Остаток не хранится в поле (AR-10).

Себестоимость (`unit_cost`) и `stock_value` / поля стоимости в ответах — только при праве
`view_cost` (BR-39). Без права поля отсутствуют или `null`.

`document_ref` / `source_ref` — строка `имя_модели:id` (например `inventory:12`).

---

## Перечисления

`lot_condition`: `new`, `used`, `refurbished`

`lot_source`: `purchase`, `teardown`, `exchange`, `loaner`, `client`

`movement_kind`: `purchase_in`, `transfer_out`, `transfer_in`, `order_out`, `order_return`,
`sale_out`, `sale_return`, `teardown_in`, `teardown_out`, `write_off`, `inventory_adjust`,
`client_in`, `client_out`

`inventory_status`: `draft`, `posted`

---

## Эндпоинты

### GET /api/v1/parts/{id}/lots/

Назначение: партии позиции с остатками  
Право: аутентифицированный; `unit_cost` — при `view_cost`

Query: `warehouse`, `owner` (`null`/пусто — собственность сервиса; omit — все),
`condition`, `only_positive` (bool, default true)

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| part | int | |
| condition | string | |
| unit_cost | string\|null | скрыто без `view_cost` |
| sale_price | string\|null | цена партии или null → брать из part |
| source | string | |
| source_ref | string | |
| barcode | string | |
| received_at | datetime | |
| note | string | |
| balance | string | остаток (агрегация), с учётом фильтров |
| placements | list | `[{warehouse_id, warehouse_name, owner_id, owner_name, quantity}]` |

---

### GET /api/v1/lots/

Назначение: список партий  
Право: аутентифицированный

Query: `page`, `page_size`, `ordering` (`received_at`, `-received_at`, `id`),
`part`, `warehouse`, `owner`, `condition`, `source`, `search` (артикул/имя/штрихкод),
`only_positive`

Ответ 200 — как элемент `parts/{id}/lots`, плюс `part_article`, `part_name`.

---

### GET /api/v1/lots/{id}/

Назначение: карточка партии с историей движений  
Право: аутентифицированный; себестоимость — `view_cost`

Ответ 200: поля партии + `balance`, `placements`, `movements` (краткий список или
ссылка на отдельный эндпоинт истории).

Элемент `movements`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| warehouse | int | |
| warehouse_name | string | |
| owner | int\|null | |
| quantity | string | со знаком |
| kind | string | |
| document_ref | string | |
| comment | string | |
| created_at | datetime | |
| created_by | int\|null | |

---

### GET /api/v1/lots/{id}/pick-preview/

Назначение: что выберет FIFO для количества (до подтверждения)  
Право: storekeeper, admin (и роли, списывающие со склада)

Query: `quantity` (обязательно), `warehouse` (обязательно), `condition`, `owner`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| allocations | list | `[{lot_id, barcode, condition, quantity, unit_cost?}]` |
| total | string | запрошенное количество |

Ошибки: `insufficient_stock` (BR-02) — 400.

---

### GET /api/v1/stock/

Назначение: остатки с фильтрами и итоговой стоимостью  
Право: аутентифицированный; `stock_value` / `unit_cost` — `view_cost`

Query: `warehouse`, `owner`, `condition`, `category`, `only_below_min` (bool),
`search`, `page`, `page_size`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| count | int | |
| next | url\|null | |
| previous | url\|null | |
| stock_value | string\|null | стоимость запаса сервиса (BR-12), null без `view_cost` |
| results | list | строки |

Элемент `results` (группировка по номенклатуре; партии — вложенно или отдельным запросом):
| Поле | Тип | Описание |
| --- | --- | --- |
| part | int | |
| article | string | |
| name | string | |
| unit | string | |
| quantity | string | |
| min_stock | string | |
| below_min | bool | |
| unit_cost_avg | string\|null | опционально; только `view_cost` |

---

### POST /api/v1/stock/transfers/

Назначение: перемещение между складами (пара движений, BR-05)  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | да | |
| from_warehouse | int | да | |
| to_warehouse | int | да | |
| quantity | string | да | > 0 |
| owner | int\|null | нет | null — сервис |
| comment | string | нет | |

Ответ 201:
| Поле | Тип | Описание |
| --- | --- | --- |
| document_ref | string | сгенерированный ref операции |
| movements | list | два движения: `transfer_out`, `transfer_in` |

Ошибки: `insufficient_stock` (BR-02), `same_warehouse` (BR-05).

---

### POST /api/v1/stock/write-offs/

Назначение: списание с обязательной причиной  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | да | |
| warehouse | int | да | |
| quantity | string | да | > 0 |
| reason | string | да | непустая |
| owner | int\|null | нет | |

Ответ 201: объект движения `write_off`.

Ошибки: `insufficient_stock`, `write_off_reason_required`.

---

### GET /api/v1/inventories/

Назначение: список инвентаризаций  
Право: storekeeper, admin

Query: `warehouse`, `status`, `page`, `page_size`, `ordering`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| warehouse | int | |
| warehouse_name | string | |
| date | date | |
| status | string | `draft` / `posted` |
| comment | string | |
| created_by | int | |
| posted_at | datetime\|null | |
| created_at | datetime | |

---

### POST /api/v1/inventories/

Назначение: создать черновик инвентаризации  
Право: storekeeper, admin

Запрос: `warehouse` (int, да), `date` (date, нет), `comment` (string, нет)

Ответ 201: объект инвентаризации (`status=draft`).

---

### GET /api/v1/inventories/{id}/

Назначение: карточка с строками  
Право: storekeeper, admin

Ответ 200: поля документа + `items`.

---

### GET /api/v1/inventories/{id}/lines/

Назначение: строки инвентаризации  
Право: storekeeper, admin

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| lot | int | |
| lot_barcode | string | |
| part_article | string | |
| owner | int\|null | |
| expected_quantity | string | |
| actual_quantity | string | |
| difference | string | actual − expected |

---

### PUT/PATCH /api/v1/inventories/{id}/lines/

Назначение: задать/обновить фактические количества (черновик)  
Право: storekeeper, admin

Запрос: список или одна строка `{lot, owner?, actual_quantity}`

Ответ 200: обновлённые строки.

Ошибки: `inventory_not_draft` (AR-08).

---

### POST /api/v1/inventories/{id}/apply/

Назначение: провести инвентаризацию (движения `inventory_adjust`)  
Право: storekeeper, admin

Запрос: пустое тело или `{}`

Ответ 200: проведённый документ (`status=posted`) + созданные движения (кратко).

Ошибки: `inventory_not_draft`, `inventory_empty`.

---

## Ошибки бизнес-правил (ориентир)

| code | rule | Когда |
| --- | --- | --- |
| insufficient_stock | BR-02 | списание / FIFO / перемещение сверх остатка |
| same_warehouse | BR-05 | from == to |
| same_owner | BR-06 | owner == new_owner |
| write_off_reason_required | | пустая причина списания |
| inventory_not_draft | AR-08 | правка/повторное проведение |
| inventory_empty | | проведение без строк |
| non_positive_quantity | | quantity ≤ 0 |

---

## Вне объёма этого контракта

Закупки, расход в заказ, давальческие сценарии UI, продажи — слои 05–09.
Смена владельца (`change_owner`) доступна сервисом; отдельный публичный эндпоинт
можно добавить позже (`TODO(слой 07)`), если понадобится в UI давальческих.
