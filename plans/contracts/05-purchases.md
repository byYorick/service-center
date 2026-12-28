# Контракт слоя 05 — Закупки

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.trade.services.purchases`
(`create_draft`, `update_draft`, `delete_draft`, `post`, `void`),
селекторы `apps.trade.selectors` (`purchase_total`, `search_purchases`,
`pending_for_order`).

Касса: `apps.finance.services.cash` — заглушка `register` / `reverse`
с `TODO(слой 08)`. Проведение закупки вызывает `register(kind=purchase_expense)`
(BR-32); отмена — `reverse` (BR-33).

Движения склада только через `warehouse.services.stock` (`create_lot` + `receive`
с `kind=purchase_in` на `service_main`, AR-02). `document_ref` / `source_ref`:
`purchase:{id}`.

`unit_cost` в ответе — только при праве `view_cost` (BR-39). Без права поле
отсутствует или `null`.

Позиция черновика принимает необязательный список `placements`:
`[{location, quantity}]`. Пустой список означает приход на `UNPLACED`.
В ответе позиция содержит `placements`, `suggested_locations` и `unplaced_quantity`.
Для черновика прихода по заявке состав строк фиксирован, размещение можно обновить.

Себестоимость партии = `unit_cost` позиции и далее неизменна (BR-03).

---

## Перечисления

`purchase_status`: `draft`, `posted`, `voided`

`lot_condition` (позиция): `new`, `used`, `refurbished` — как в складе

---

## Права

| Действие | Право |
| --- | --- |
| Список / карточка | `trade.view_purchase` (все роли) |
| Создать / изменить / удалить черновик | `trade.add_purchase` / `change_purchase` / `delete_purchase` (admin, storekeeper) |
| Провести | `trade.change_purchase` (admin, storekeeper) |
| Отменить проведение | `trade.void_document` (admin) |
| Себестоимость в ответе | `warehouse.view_cost` |

---

## Эндпоинты

### GET /api/v1/purchases/

Назначение: список закупок  
Право: `trade.view_purchase`

Query: `page`, `page_size`, `ordering` (`date`, `-date`, `id`, `-id`),
`search` (номер документа поставщика, имя поставщика), `supplier`, `status`,
`date_from`, `date_to`

Ответ 200 включает `period_total`, сумму всех закупок с учётом фильтров до
пагинации. Без права `warehouse.view_cost` значение равно `null`.

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| supplier | int | |
| supplier_name | string | |
| date | date | |
| document_number | string | |
| status | string | |
| total | string(decimal) | Σ(quantity × unit_cost); без `view_cost` — `null` |
| comment | string | |
| created_by | int | |
| created_by_name | string | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |
| items_count | int | |

---

### POST /api/v1/purchases/

Назначение: создать черновик закупки  
Право: `trade.add_purchase`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| supplier | int | да | |
| date | date | нет | по умолчанию сегодня |
| document_number | string | нет | |
| comment | string | нет | |
| items | list | да | ≥ 1 позиция |

Элемент `items`:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| part | int | да | |
| condition | string | да | `lot_condition` |
| quantity | string(decimal) | да | > 0 |
| unit_cost | string(decimal) | да | ≥ 0 |
| sale_price | string(decimal)\|null | нет | в партию при проведении |
| reserved_for_order | int\|null | нет | заказ-наряд, ожидающий запчасть |

Ответ 201: карточка закупки (`status=draft`). Движений и кассы нет (AR-07).

Ошибки: `purchase_empty`, `non_positive_quantity`, `negative_amount`,
`invalid_lot_condition`

---

### GET /api/v1/purchases/{id}/

Назначение: карточка закупки с позициями  
Право: `trade.view_purchase`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| supplier | int | |
| supplier_name | string | |
| date | date | |
| document_number | string | |
| status | string | |
| total | string(decimal)\|null | скрыто без `view_cost` |
| comment | string | |
| cash_transaction_id | int\|null | stub id до слоя 08; затем FK |
| created_by | int | |
| created_by_name | string | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |
| created_at | datetime | |
| updated_at | datetime | |
| items | list | см. ниже |

Элемент `items`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| part | int | |
| part_article | string | |
| part_name | string | |
| condition | string | |
| quantity | string(decimal) | |
| unit_cost | string(decimal)\|null | скрыто без `view_cost` |
| sale_price | string(decimal)\|null | |
| line_total | string(decimal)\|null | quantity × unit_cost; скрыто без `view_cost` |
| reserved_for_order | int\|null | |
| reserved_for_order_number | string\|null | номер заказ-наряда |
| lot | int\|null | после проведения |

---

### PATCH /api/v1/purchases/{id}/

Назначение: изменить черновик (шапка и/или полная замена `items`)  
Право: `trade.change_purchase`

Тело: любые поля из POST; если передан `items` — полная замена позиций.

Ответ 200: карточка.

Ошибки: `purchase_not_draft` (AR-08) если `status != draft`.

---

### DELETE /api/v1/purchases/{id}/

Назначение: удалить черновик  
Право: `trade.delete_purchase`

Ответ 204.

Ошибки: `purchase_not_draft` — проведённый/отменённый не удаляется (BR-41); нужна отмена.

---

### POST /api/v1/purchases/{id}/post

Назначение: провести закупку  
Право: `trade.change_purchase`

Тело: пустое `{}` или без тела.

Атомарно (AR-07): для каждой позиции — партия (`source=purchase`, `unit_cost` из
позиции, `sale_price` если указана) + движение `purchase_in` на основной склад;
затем расход кассы `purchase_expense` на сумму документа (BR-32).

Ответ 200: карточка (`status=posted`, заполнены `lot`, `cash_transaction_id`,
`posted_at`).

Ошибки: `purchase_not_draft`, `purchase_empty`

---

### POST /api/v1/purchases/{id}/void

Назначение: отменить проведённую закупку  
Право: `trade.void_document`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| reason | string | нет | комментарий к обратной кассовой операции |

Обратные движения по созданным партиям + `cash.reverse` (BR-33). Статус → `voided`.
Если хотя бы одна партия уже частично израсходована — отказ.

Ответ 200: карточка (`status=voided`, `voided_at`).

Ошибки:
| code | Когда |
| --- | --- |
| `purchase_not_posted` | статус не `posted` |
| `purchase_lot_consumed` | остаток партии на `service_main` ≠ quantity позиции |

---

### POST /api/v1/purchases/{id}/print-labels

Назначение: печать этикеток на приход  
Право: аутентифицированный с доступом к закупке

**TODO(слой 12):** заглушка. Пока ответ 501:

```json
{
  "detail": "Печать этикеток закупок будет в слое 12",
  "code": "not_implemented",
  "rule": "",
  "fields": {}
}
```

---

### GET /api/v1/purchases/pending-for-order/{order_id}/

Назначение: позиции закупок, зарезервированные под заказ-наряд  
Право: `trade.view_purchase` + доступ к заказу

Ответ 200 — список (без пагинации или с `page` по общим правилам; предпочтительно
`{count, results}` без next/previous при малом объёме):

| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | id позиции |
| purchase | int | |
| purchase_date | date | |
| purchase_status | string | |
| part | int | |
| part_article | string | |
| part_name | string | |
| condition | string | |
| quantity | string(decimal) | |
| unit_cost | string(decimal)\|null | скрыто без `view_cost` |
| lot | int\|null | |
| reserved_for_order | int | |

Исключаются позиции отменённых закупок (`voided`).

---

## Ошибки (сводка)

| code | rule | Когда |
| --- | --- | --- |
| `purchase_not_draft` | AR-08 | правка/удаление не-черновика |
| `purchase_not_posted` | | void не для `posted` |
| `purchase_empty` | | нет позиций |
| `purchase_lot_consumed` | | void при частичном расходе партии |
| `non_positive_quantity` | | quantity ≤ 0 |
| `negative_amount` | BR-03 | unit_cost / sale_price < 0 |
| `invalid_lot_condition` | | неизвестное condition |
| `not_implemented` | | print-labels до слоя 12 |

---

## Замечания для API-слоя

- Вьюхи тонкие: только вызов сервисов `purchases.*` (AR-01).
- `total` и `unit_cost` не отдавать без `view_cost` (AR-16, BR-39).
- `Idempotency-Key` на `post` / `void` — по общим конвенциям.
- Поставщики уже в `plans/contracts/03-catalogs.md` (`/api/v1/suppliers/`).
