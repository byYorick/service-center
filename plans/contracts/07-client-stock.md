# Контракт слоя 07 — Давальческий учёт

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.warehouse.services.consignment`
(`receive_from_client`, `take_for_repair`, `return_to_client`, `receive_removed_part`,
`assert_lot_sellable` — заготовка BR-09 для слоя 09),
селекторы `client_stock`, `client_movements`, `client_reconciliation_rows`, `lot_is_sellable`,
`stock_value` (исключает owner IS NOT NULL, BR-12).
Расширение `orders.services.parts.add_part` / `remove_part` для давальческих.

Движения создаются только через `stock.py` (AR-02). `warehouse` не импортирует `orders`
(AR-03): `take_for_repair` / `receive_removed_part` принимают объект заказа duck-typing
(`pk`, `client`).

`document_ref`:
- приход — `clientreceipt:{id}`
- забор / снятие — `repairorder:{id}` / `repairorder:{id}:removed`
- возврат — `client_return:{lot_id}`
- списание в заказ — `orderpart:{id}` (как в слое 06)

Партии: `source=client`, `unit_cost="0.00"`, владелец на движениях = клиент.
Учётная цена клиента хранится в `ClientReceiptItem.client_unit_price`, не в `unit_cost`.

Себестоимость / `stock_value` — только при праве `view_cost` (BR-39).
`is_sellable` в ответе партии — `false` при `source=client` (BR-09).

---

## Перечисления

`client_receipt_status`: `draft`, `posted`

(прочие — как в `plans/contracts/04-warehouse.md`: `lot_source` включает `client`,
`movement_kind` включает `client_in` / `client_out`)

---

## Эндпоинты

### GET /api/v1/client-receipts/

Назначение: список приходов давальческих  
Право: storekeeper, admin (и роли с правом склада)

Query: `page`, `page_size`, `ordering` (`date`, `-date`, `id`), `client`, `warehouse`,
`status`, `date_from`, `date_to`, `search` (номер документа клиента)

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| client | int | |
| client_name | string | |
| warehouse | int | склад клиента |
| warehouse_name | string | |
| document_number | string | номер документа клиента |
| date | date | дата документа |
| status | string | |
| comment | string | |
| created_by | int | |
| posted_at | datetime\|null | |
| created_at | datetime | |
| items_count | int | |

---

### POST /api/v1/client-receipts/

Назначение: создать и провести приход давальческих (сервис `receive_from_client`)  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| client | int | да | |
| warehouse | int | да | `kind=client`, принадлежит client |
| document_number | string | нет | |
| date | date | нет | по умолчанию сегодня |
| comment | string | нет | |
| items | list | да | ≥ 1 |

Элемент `items`:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| part | int | да | |
| quantity | string | да | > 0 |
| client_unit_price | string | нет | учётная цена клиента, default `"0.00"` |
| condition | string | нет | default `new` |
| note | string | нет | |

Ответ 201: карточка прихода с `items` (см. GET detail).

Ошибки: `receipt_empty`, `not_client_warehouse`, `warehouse_client_mismatch`,
`non_positive_quantity`, `negative_amount`, `invalid_lot_condition`.

---

### GET /api/v1/client-receipts/{id}/

Назначение: карточка прихода с позициями  
Право: storekeeper, admin

Ответ 200: поля списка + `items`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| part | int | |
| part_article | string | |
| part_name | string | |
| quantity | string | |
| client_unit_price | string | |
| condition | string | |
| note | string | |
| lot | int\|null | созданная партия |

---

### GET /api/v1/clients/{id}/stock/

Назначение: остатки клиента по складам (и зоне давальческих сервиса)  
Право: аутентифицированный с доступом к клиенту / складу

Query: `warehouse` (опционально — один склад), `page`, `page_size`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| lot | int | |
| barcode | string | |
| part | int | |
| part_article | string | |
| part_name | string | |
| warehouse | int | |
| warehouse_name | string | |
| warehouse_kind | string | `client` / `consignment_zone` / … |
| quantity | string | |
| is_sellable | bool | всегда `false` для давальческих |
| unit_cost | string\|null | `"0.00"` или скрыто без `view_cost` |

Сводно по клиенту: без `warehouse`. По складу — с фильтром.

---

### GET /api/v1/clients/{id}/stock/movements/

Назначение: движения давальческих за период  
Право: как у stock

Query: `warehouse`, `date_from`, `date_to` (datetime), `page`, `page_size`,
`ordering` (`created_at`, `-created_at`)

Ответ 200 — элемент как движение в контракте 04 (`id`, `lot`, `warehouse`, `owner`,
`quantity`, `kind`, `document_ref`, `comment`, `created_at`, `created_by`) +
`part_article`, `part_name`.

Сходимость: сумма `quantity` за период по `owner=client` равна изменению остатка
(проверяется сервисом/отчётом).

---

### POST /api/v1/clients/{id}/stock/take-for-repair/

Назначение: забор детали в зону давальческих без смены владельца (BR-08)  
Право: storekeeper, admin, receptionist

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | да | `source=client` |
| quantity | string | да | > 0 |
| order | int | да | заказ этого же клиента |
| from_warehouse | int | нет | если партия на нескольких складах клиента |

Ответ 201:
| Поле | Тип | Описание |
| --- | --- | --- |
| document_ref | string | `repairorder:{id}` |
| movements | list | `transfer_out` + `transfer_in` |

Ошибки: `not_consignment_lot`, `foreign_part_in_order` (BR-10), `insufficient_stock` (BR-02),
`no_client_stock`, `ambiguous_warehouse`, `not_client_warehouse`.

---

### POST /api/v1/clients/{id}/stock/return/

Назначение: возврат из зоны давальческих на склад клиента  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | да | |
| quantity | string | да | > 0 |
| warehouse | int | да | склад этого клиента |
| from_warehouse | int | нет | default — зона давальческих |

Ответ 201: `document_ref` + пара движений transfer.

Ошибки: `not_consignment_lot`, `foreign_part_in_order`, `insufficient_stock`,
`not_client_warehouse`.

---

### POST /api/v1/clients/{id}/stock/receive-removed/

Назначение: приход снятой неисправной детали на склад клиента  
Право: storekeeper, admin, receptionist

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| order | int | да | заказ клиента |
| part | int | да | |
| quantity | string | да | |
| warehouse | int | да | склад клиента |
| note | string | нет | |

Ответ 201: созданная партия (`source=client`, `condition=used`, `unit_cost="0.00"`).

---

### GET /api/v1/reports/client-consignment/

Назначение: отчёт об использовании давальческих (данные; PDF/Excel — слои 13/14)  
Право: admin, storekeeper; фильтр по клиенту

Query: `client` (обязательно), `date_from`, `date_to`, `warehouse`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| client | int | |
| period | object | `{from, to}` |
| opening_balance | string | сумма qty на начало (агрегация) |
| receipts | string | приходы за период |
| taken_for_repair | string | заборы |
| issued_to_orders | string | списания в заказы |
| returned | string | возвраты |
| closing_balance | string | |
| lines | list | детализация по номенклатуре/партиям |
| movements_sum | string | сумма quantity движений; сходится с изменением остатка |

---

## Связь с заказами (слой 06)

`POST /api/v1/orders/{id}/parts/` при `lot.source=client`:

- склад по умолчанию — зона давальческих;
- `price` и `unit_cost` принудительно `"0.00"`, `is_consignment=true` (BR-11);
- чужой владелец → 400 `foreign_part_in_order` (BR-10);
- позиция в акте есть, в `parts_total` / маржу не входит.

---

## Партии: поле `is_sellable`

В ответах `lots` / `parts/{id}/lots` добавить:

| Поле | Тип | Описание |
| --- | --- | --- |
| is_sellable | bool | `false` если `source=client` (BR-09) |

Продажа (слой 09) обязана вызывать `consignment.assert_lot_sellable` →
`consignment_not_sellable`.

---

## Инвентаризация / сверка склада клиента

Существующие `inventories` (контракт 04) работают с `owner=client`.
Дополнительно при создании черновика на `kind=client` API может вызвать
`inventory.seed_client_reconciliation` — предзаполнение `expected`/`actual` учётными
остатками для акта сверки.

---

## Коды ошибок слоя

| code | rule | Когда |
| --- | --- | --- |
| `consignment_not_sellable` | BR-09 | попытка продать давальческую |
| `foreign_part_in_order` | BR-10 | списание/забор чужой детали |
| `not_consignment_lot` | BR-08 | операция не для `source=client` |
| `not_client_warehouse` | — | склад не `kind=client` |
| `warehouse_client_mismatch` | — | склад другого клиента |
| `receipt_empty` | — | приход без позиций |
| `no_client_stock` | BR-02 | нет остатка на складе клиента |
| `ambiguous_warehouse` | — | нужен явный `from_warehouse` |
| `insufficient_stock` | BR-02 | как в слое 04 |
