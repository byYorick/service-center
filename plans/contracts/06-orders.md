# Контракт слоя 06 — Заказ-наряды

Уровень API реализован (work-types из слоя 03 + заказы). Контракт фиксирует форму
эндпоинтов заказов.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.orders.services.orders` (`create`, `transition`,
`available_transitions`, `assign_technician`), `apps.orders.services.works`,
`apps.orders.services.parts` (списание только через `warehouse.services.stock`, AR-02),
селекторы `apps.orders.selectors` (`order_totals`, `orders_visible_to`, `status_history`,
`search_orders`). Машина статусов: `apps.orders.workflow.TRANSITIONS`.

`WorkType` API уже описан в `plans/contracts/03-catalogs.md` (`/api/v1/work-types/`) —
не дублировать и не ломать.

Мастер видит только свои заказы (BR-40): фильтрация в queryset через
`orders_visible_to` / `get_order_for_user`, не только на клиенте.

Себестоимость и маржа (`cost_total`, `margin`, `unit_cost` в позициях) — только при праве
`view_cost` (BR-39). Без права поля отсутствуют или `null`.

`document_ref` движений склада: `orderpart:{id}`.

---

## Перечисления

`order_status`: `accepted`, `diagnostics`, `approval`, `awaiting_parts`, `in_repair`,
`ready`, `issued`, `declined`, `irreparable`, `warranty_return`

`closure_type`: `repair`, `exchange`, `declined`, `irreparable` (пусто до выдачи)

`order_urgency`: `normal`, `urgent`

Переходы статусов — только из `workflow.TRANSITIONS` (BR-14). Иной переход —
`invalid_transition`. Диагностику и согласование можно пропустить:
`accepted → in_repair`, `diagnostics → in_repair`.

---

## Что считает сервер (BR-18)

Фронтенд не пересчитывает. Источник — `order_totals` / поля карточки:

| Поле | Формула |
| --- | --- |
| works_total | Σ(quantity × price − discount) по OrderWork |
| parts_total | Σ(quantity × price) по своим OrderPart (`is_consignment=false`) |
| loaner_total | Σ exchange_price по исходам exchanged — **TODO(слой 10)**, пока `"0.00"` |
| discount | скидка заказа |
| total | works_total + parts_total + loaner_total − discount |
| cost_total | Σ(quantity × unit_cost) по OrderPart |
| margin | total − cost_total |
| paid | Σ advance/final − refund |
| deposit_applied | Σ deposit_applied |
| debt | total − paid − deposit_applied (BR-19) |

---

## Эндпоинты

### GET /api/v1/orders/

Назначение: список заказ-нарядов  
Право: аутентифицированный; мастер — только свои (BR-40)

Query: `page`, `page_size`, `ordering` (`accepted_at`, `-accepted_at`, `promised_at`,
`-promised_at`, `number`, `status`), `search` (номер, клиент, телефон, серийный номер,
штрихкод), `status`, `technician`, `client`, `overdue` (bool — `promised_at < now` и
статус не `issued`), `accepted_from`, `accepted_to` (дата/datetime)

Ответ 200 — элемент `results` (краткий):
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| number | string | `ГОД-ННННН` |
| status | string | |
| client | int | |
| client_name | string | |
| device | int | |
| device_label | string | kind/brand/model или аналог |
| technician | int\|null | |
| technician_name | string\|null | |
| receptionist | int | |
| accepted_at | datetime | |
| promised_at | datetime\|null | |
| closed_at | datetime\|null | |
| urgency | string | |
| barcode | string | |
| is_overdue | bool | вычисляемое |
| total | string(decimal) | BR-18 |
| paid | string(decimal) | BR-19 |
| debt | string(decimal) | BR-19 |

---

### POST /api/v1/orders/

Назначение: приём оборудования (создание заказ-наряда)  
Право: receptionist, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| client | int | да | |
| device | int | да | оборудование этого клиента |
| defect_declared | string | нет | неисправность со слов клиента (может быть пустой) |
| completeness | string | нет | |
| appearance | string | нет | |
| urgency | string | нет | default `normal` |
| promised_at | datetime\|null | нет | |
| estimate | string(decimal)\|null | нет | |
| discount | string(decimal) | нет | default `"0.00"` |
| warranty_days | int | нет | default 30 |
| diagnosis | string | нет | |
| technician | int\|null | нет | назначить сразу |

Массовый приём (тот же URL): тело `{ client, items: [{ device, defect_declared?,
completeness?, appearance? }, ...], urgency?, promised_at?, estimate?, discount?,
warranty_days?, diagnosis?, technician? }`. Ответ 201: `{ items: [карточка, ...] }`.
Повторяющееся оборудование в `items` — `duplicate_device`. Пустой `items` —
`items_required` / ошибка сериализатора.

Ответ 201 (одиночный): полная карточка (как GET by id), статус `accepted`, номер и штрихкод
выданы сервером. Пишется начальный `StatusChange` (from пустой → `accepted`).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | device_client_mismatch | | device не принадлежит client |
| 400 | duplicate_device | | одно оборудование дважды в массовом приёме |
| 400 | invalid_urgency | | неизвестная срочность |
| 400 | negative_amount | | estimate/discount < 0 |

---

### GET /api/v1/orders/{id}/

Назначение: карточка заказа со всеми блоками и суммами  
Право: аутентифицированный; мастер — только свой (BR-40 → 404)

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| number | string | |
| status | string | |
| closure_type | string | |
| client | int | + вложенно `client_name`, `client_phone` по удобству |
| device | int | + краткие поля устройства |
| receptionist | int | |
| technician | int\|null | |
| accepted_at | datetime | |
| promised_at | datetime\|null | |
| closed_at | datetime\|null | |
| defect_declared | string | |
| completeness | string | |
| appearance | string | |
| diagnosis | string | |
| urgency | string | |
| estimate | string(decimal)\|null | |
| discount | string(decimal) | |
| warranty_days | int | |
| barcode | string | |
| issued_with_debt | bool | заполняется в слое 08 (BR-17) |
| works | list | позиции работ |
| parts | list | позиции запчастей |
| available_transitions | list[string] | из `available_transitions` |
| works_total | string(decimal) | |
| parts_total | string(decimal) | |
| loaner_total | string(decimal) | TODO слой 10 |
| total | string(decimal) | |
| cost_total | string(decimal)\|null | скрыто без `view_cost` |
| margin | string(decimal)\|null | скрыто без `view_cost` |
| paid | string(decimal) | TODO слой 08 |
| deposit_applied | string(decimal) | TODO слой 08 |
| debt | string(decimal) | TODO слой 08 |
| is_overdue | bool | |
| is_readonly | bool | `closed_at is not null` (BR-20) |

Элемент `works`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| work_type | int | |
| work_type_name | string | |
| quantity | string(decimal) | |
| price | string(decimal) | |
| discount | string(decimal) | |
| performer | int\|null | |
| line_total | string(decimal) | quantity × price − discount |

Элемент `parts`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| lot | int | |
| part | int | |
| part_article | string | |
| part_name | string | |
| quantity | string(decimal) | |
| price | string(decimal) | |
| unit_cost | string(decimal)\|null | скрыто без `view_cost` |
| is_consignment | bool | |
| warehouse | int | склад списания |
| line_total | string(decimal) | quantity × price |

Ошибки: 404 если нет или недоступен (BR-40).

---

### PATCH /api/v1/orders/{id}/

Назначение: правка незакрытых полей карточки (диагноз, срок, срочность, скидка, estimate)  
Право: receptionist, admin; мастер — свои в допустимых статусах  
Ограничение: при `closed_at` — 400 `order_closed` (BR-20). Назначение мастера —
предпочтительно через отдельный action ниже.

Запрос (все поля опциональны): `diagnosis`, `promised_at`, `urgency`, `discount`,
`estimate`, `completeness`, `appearance`, `warranty_days`.

---

### POST /api/v1/orders/{id}/assign-technician/

Назначение: назначить мастера  
Право: receptionist, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| technician | int | да | пользователь с ролью technician |

Ответ 200: карточка или `{id, technician, technician_name, available_transitions}`.  
Ошибки: `order_closed` (BR-20).

---

### POST /api/v1/orders/{id}/transition/

Назначение: смена статуса  
Право: receptionist, admin; мастер — свои заказы (BR-40)

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| to_status | string | да | целевой статус из available_transitions |
| comment | string | нет | в StatusChange |

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| status | string | новый |
| closure_type | string | |
| closed_at | datetime\|null | |
| available_transitions | list[string] | обновлённый список |
| status_change | object | `{id, from_status, to_status, user, created_at, comment}` |

При переходе в `issued` выставляются `closed_at` и `closure_type` (по исходящему статусу).
При `warranty_return` заказ снова редактируем (`closed_at=null`).

Предусловия «выдан» (список `ISSUED_PRECONDITIONS` в workflow, без переписывания
`transition`):
- **TODO(слой 10):** BR-16 — запрет при LoanerIssue `pending` → `loaner_issue_pending`
- **TODO(слой 08):** BR-17 — запрет при ненулевом долге (кроме admin + `issued_with_debt`)
  → `outstanding_debt`

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | invalid_transition | BR-14 | нет в TRANSITIONS |
| 400 | loaner_issue_pending | BR-16 | TODO слой 10 |
| 400 | outstanding_debt | BR-17 | TODO слой 08 |

---

### GET /api/v1/orders/{id}/history/

Назначение: история статусов (BR-15, только чтение)  
Право: как у карточки заказа

Ответ 200 — список (или paginated `results`):
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| from_status | string | пусто на приёме |
| to_status | string | |
| user | int | |
| user_name | string | |
| created_at | datetime | |
| comment | string | |

История неизменяема: нет PATCH/DELETE.

---

### GET /api/v1/orders/{id}/works/

### POST /api/v1/orders/{id}/works/

Назначение: список / добавление работы  
Право: чтение — как карточка; запись — receptionist, technician (свои), admin

POST запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| work_type | int | да | активный вид работ |
| quantity | string(decimal) | нет | default `"1"` |
| price | string(decimal) | нет | default из WorkType |
| discount | string(decimal) | нет | default `"0.00"` |
| performer | int\|null | нет | default technician заказа |

Ответ 201: элемент работы (+ обновлённые суммы карточки опционально в том же ответе
или клиент инвалидирует GET).

Ошибки: `order_closed` (BR-20), `work_type_inactive`, `non_positive_quantity`,
`negative_amount`.

---

### DELETE /api/v1/orders/{id}/works/{work_id}/

Назначение: удалить работу  
Право: как POST works  
Ошибки: `order_closed` (BR-20), 404.

---

### GET /api/v1/orders/{id}/parts/

### POST /api/v1/orders/{id}/parts/

Назначение: список / списание запчасти в заказ  
Право: чтение — как карточка; запись — receptionist, technician (свои), storekeeper, admin

POST запрос (один из вариантов):
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | условно | явная партия |
| part | int | условно | без lot — FIFO по номенклатуре (BR-04) |
| quantity | string(decimal) | да | > 0 |
| warehouse | int | нет | default основной склад сервиса |
| price | string(decimal) | нет | иначе lot.sale_price или part.sale_price |

Ответ 201: одна позиция или список (FIFO может разбить на несколько OrderPart).
`unit_cost` фиксируется с партии на момент списания.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | order_closed | BR-20 | заказ закрыт |
| 400 | lot_or_part_required | | нет ни lot, ни part |
| 400 | insufficient_stock | BR-02 | не хватает остатка |
| 400 | non_positive_quantity | | quantity ≤ 0 |

Давальческие детали — **TODO(слой 07)**.

---

### DELETE /api/v1/orders/{id}/parts/{part_id}/

Назначение: вернуть запчасть на склад (`order_return`) и удалить позицию  
Право: как POST parts  
Ошибки: `order_closed` (BR-20), 404.

---

### GET /api/v1/orders/board/

Назначение: заказы, сгруппированные по статусам (доска)  
Право: аутентифицированный; мастер — только свои (BR-40)

Query: те же фильтры, что у списка, кроме пагинации по желанию (или лимит на колонку).

Ответ 200:
```json
{
  "columns": [
    {
      "status": "accepted",
      "label": "Принят",
      "orders": [ { "id", "number", "client_name", "promised_at", "is_overdue", "urgency", "technician_name" } ]
    }
  ]
}
```

Колонки в порядке жизненного цикла (все значения `order_status`). Просрочка —
подсветка по `is_overdue`.

---

## Ошибки (сводка)

| code | rule | HTTP | Где |
| --- | --- | --- | --- |
| invalid_transition | BR-14 | 400 | transition |
| order_closed | BR-20 | 400 | прав / works / parts / assign |
| insufficient_stock | BR-02 | 400 | parts |
| device_client_mismatch | | 400 | create |
| defect_required | | 400 | create (устарело — неисправность необязательна) |
| work_type_inactive | | 400 | works |
| lot_or_part_required | | 400 | parts |
| non_positive_quantity | | 400 | works / parts |
| negative_amount | | 400 | деньги |
| loaner_issue_pending | BR-16 | 400 | transition → issued, TODO 10 |
| outstanding_debt | BR-17 | 400 | transition → issued, TODO 08 |

---

## Точки расширения (не реализовывать в API слоя 06)

- Предусловия `ISSUED_PRECONDITIONS`: BR-16 (слой 10), BR-17 (слой 08).
- `loaner_total`, оплаты, долг, `issued_with_debt` — слои 08/10.
- Давальческие OrderPart — слой 07.
- Подмена / exchange в `closure_type` — слой 10.
