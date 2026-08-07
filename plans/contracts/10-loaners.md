# Контракт слоя 10 — Подменный фонд

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть):

- `apps.loaners.services.fund` — `create_item`, `send_to_repair`, `return_from_repair`,
  `write_off`
- `apps.loaners.services.issues` — `issue`, `resolve_return`, `resolve_exchange`,
  `resolve_lost`
- селектор `orders.selectors.loaner_total` — Σ `item.exchange_price` по исходам
  `exchanged` (BR-18)
- предусловие `orders.workflow.check_no_pending_loaner` в `ISSUED_PRECONDITIONS` (BR-16)

Залог: `deposit_in` / `deposit_out` через `finance.services.cash.register`.
Зачёт — только `finance.services.payments.apply_deposit` (API `apply_deposit` не открывать).
Движения склада — только `warehouse.services.stock` (AR-02).

`document_ref` кассы: `loanerissue:{id}`. Списание в фонд из остатков: `loaneritem:{id}`.
Приход неисправной детали при обмене: `loanerissue:{id}`, партия `source_ref=order:{id}`.

Штрихкод единицы: префикс `3` + id (BR-43). TODO(слой 12): единый сервис штрихкодов.

Печать актов подмены — слой 13. Отчёт `loaners-on-hand` может жить в `reports`
(слой 14) или здесь как тонкий view над селектором — на усмотрение API.

---

## Перечисления

`loaner_item_state`: `in_fund`, `at_client`, `sold`, `repairing`, `written_off`

`loaner_origin`: `purchase`, `exchange`, `own_stock`

`loaner_resolution`: `pending`, `returned`, `exchanged`, `lost`

`deposit_action`: `refund`, `apply`

`lot_condition` (для `condition` / `condition_on_return`): `new`, `used`, `refurbished`

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| loaner_total | Σ exchange_price единиц по LoanerIssue.resolution=exchanged (BR-18) |
| total заказа | works_total + parts_total + loaner_total − discount |
| deposits_on_hand | как в контракте 08 (залоги подмен входят) |
| invested_cost | накопленная сумма вложений при `return_from_repair` (BR-27) |

Фронтенд суммы и долг не пересчитывает. Диалог обмена показывает preview
(цена обмена, зачёт залога, доплата/разница) из полей карточки, не локальным float.

---

## Права

| Действие | Право (ориентир) |
| --- | --- |
| Список / карточка фонда | аутентифицированный; storekeeper, receptionist, admin |
| Постановка / списание / ремонт единицы | admin, storekeeper |
| Выдача / разрешение по заказу | receptionist, admin (`orders.change_repairorder`) |
| Отчёт на руках | как список фонда |

Точные codename прав — зафиксировать во вьюхе; при необходимости data-миграция групп.

---

## Эндпоинты

### GET /api/v1/loaner-items/

Назначение: список подменного фонда  
Право: см. таблицу прав

Query: `page`, `page_size`, `ordering` (`inventory_no`, `state`, `due` — по активной
выдаче), `search` (inventory_no, serial_number, barcode, part article/name),
`state`, `part`, `overdue` (bool — есть pending-выдача с `due_date < today`)

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| inventory_no | string | |
| barcode | string | |
| part | int | |
| part_article | string | |
| part_name | string | |
| condition | string | lot_condition |
| state | string | loaner_item_state |
| exchange_price | string(decimal) | |
| acquired_cost | string(decimal) | только при `view_cost` (BR-39), иначе отсутствует/`null` |
| invested_cost | string(decimal) | только при `view_cost` |
| origin | string | |
| current_holder | object\|null | при state=at_client: `{order_id, order_number, client_id, client_name, due_date, issue_id}` |
| overdue | bool | |

---

### POST /api/v1/loaner-items/

Назначение: постановка единицы в фонд  
Право: storekeeper, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| part_id | int | да | номенклатура |
| inventory_no | string | да | уникальный |
| serial_number | string | нет | |
| condition | string | нет | default `used` |
| exchange_price | string(decimal) | да | ≥ 0 |
| acquired_cost | string(decimal) | да* | *для own_stock берётся из партии |
| origin | string | да | loaner_origin |
| origin_order_id | int | нет | |
| source_lot_id | int | да* | обязателен при origin=own_stock |
| source_warehouse_id | int | нет | default service_main |

Ответ 201: карточка единицы (как GET detail без истории).

Ошибки: `inventory_no_required`, `invalid_loaner_origin`, `source_lot_required`,
`insufficient_stock` (BR-02) при own_stock.

---

### GET /api/v1/loaner-items/{id}/

Назначение: карточка единицы с историей выдач  
Право: как список

Ответ 200: поля списка + 
| Поле | Тип | Описание |
| --- | --- | --- |
| origin_order_id | int\|null | |
| serial_number | string | |
| issues | array | история: id, order_id, order_number, issued_at, due_date, deposit_amount, resolution, resolved_at, condition_on_return, comment |

---

### POST /api/v1/loaner-items/{id}/send-to-repair/

Назначение: отправить на восстановление  
Право: storekeeper, admin

Тело: пустое `{}`. Вызов `fund.send_to_repair`. Ответ 200: единица.

Ошибки: `loaner_not_in_fund`.

---

### POST /api/v1/loaner-items/{id}/return-from-repair/

Назначение: вернуть из восстановления с накоплением invested_cost (BR-27)  
Право: storekeeper, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| invested_cost | string(decimal) | да | сумма к добавлению (≥ 0) |

Ответ 200: единица с обновлённым `invested_cost`.

Ошибки: `loaner_not_repairing`, `negative_amount`.

---

### POST /api/v1/loaner-items/{id}/write-off/

Назначение: списание единицы фонда  
Право: storekeeper, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| reason | string | да | причина |

Ответ 200: единица со `state=written_off`.

Ошибки: `write_off_reason_required`, `loaner_cannot_write_off` (at_client/sold/уже списана).

---

### GET /api/v1/orders/{id}/loaners/

Назначение: выдачи подмен по заказу  
Право: как карточка заказа (BR-40)

Ответ 200 — `{count, results}`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| item_id | int | |
| inventory_no | string | |
| barcode | string | |
| issued_at | datetime | |
| due_date | date | |
| deposit_amount | string(decimal) | |
| resolution | string | |
| resolved_at | datetime\|null | |
| condition_on_return | string | |
| comment | string | |

---

### POST /api/v1/orders/{id}/loaners/

Назначение: выдача подмены по заказу (BR-21, BR-22)  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| item_id | int | да | единица в состоянии `in_fund` |
| deposit_amount | string(decimal) | да | ≥ 0; ноль только явно (BR-22) |
| due_date | date | да | срок возврата |
| method | string | нет | способ приёма залога, default `cash` |

Атомарно: LoanerIssue pending + item→at_client + deposit_in (если сумма > 0).

Ответ 201: объект выдачи + актуальные суммы заказа при необходимости.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | loaner_not_in_fund | BR-21 | единица не in_fund |
| 400 | loaner_issue_pending | BR-21 | у единицы уже есть pending |
| 400 | negative_deposit | BR-22 | deposit < 0 |
| 400 | order_closed | BR-20 | заказ закрыт |

---

### POST /api/v1/loaner-issues/{id}/return/

Назначение: исход returned (BR-24)  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| condition_on_return | string | да | lot_condition |
| deposit_action | string | да | `refund` или `apply` |
| needs_repair | bool | нет | default false; true → state=repairing |
| comment | string | нет | |

Ответ 200: выдача + единица + при apply — блок сумм заказа (`paid`, `deposit_applied`, `debt`).

Ошибки: `issue_already_resolved` (BR-23), `invalid_deposit_action`, `order_overpay` (BR-31)
при apply сверх суммы заказа, `order_closed`.

---

### POST /api/v1/loaner-issues/{id}/exchange/

Назначение: исход exchanged (BR-25), операция необратима  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| comment | string | нет | |

Одной транзакцией: resolution=exchanged → loaner_total; item→sold; партия в обменный
фонд (unit_cost=0, used, source=exchange); order.closure_type=exchange; зачёт залога
через `apply_deposit` (если deposit > 0).

Ответ 200: выдача + `loaner_total` / `total` / `debt` / `deposit_applied` + id созданной партии.

Preview для UI (до POST): GET карточки заказа + единицы (`exchange_price`, `deposit_amount`) —
отдельный preview-эндпоинт не обязателен.

Ошибки: `issue_already_resolved` (BR-23), `order_overpay` (BR-31) если залог больше
итога после добавления цены обмена, `order_closed`.

Замечание: если `deposit_amount` > `exchange_price` + прочие строки заказа, сначала
нужна доплата работ/скидки или частичный возврат залога — сервис применяет залог целиком.

---

### POST /api/v1/loaner-issues/{id}/lost/

Назначение: исход lost (BR-26)  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| comment | string | да | причина; залог удерживается |

Ответ 200: выдача, единица `written_off`. Касса: без deposit_out / deposit_applied.

Ошибки: `issue_already_resolved`, `lost_comment_required`, `order_closed`.

---

### Расширение POST /api/v1/orders/{id}/transition/

При `to_status=issued` дополнительно к BR-17: если есть LoanerIssue `pending` →
`loaner_issue_pending` (BR-16). Фронт: предупреждение и ссылка на блок «Подмена».

Если по заказу уже оформлен обмен, `closure_type=exchange` сохраняется при выдаче
(не перезаписывается в `repair`).

Карточка заказа: `loaner_total` больше не `"0.00"`-заглушка.

---

### GET /api/v1/reports/loaners-on-hand/

Назначение: подмены у клиентов, сроки, сумма залогов  
Право: как список фонда

Query: `overdue` (bool), `client`, `page`, `page_size`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| count | int | |
| deposits_total | string(decimal) | Σ deposit_amount по pending |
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

Реализация отчёта может быть отложена в слой 14; контракт поля фиксирует здесь.

---

## Ошибки (сводка)

| code | rule | Когда |
| --- | --- | --- |
| loaner_not_in_fund | BR-21 | выдача / send-to-repair не из фонда |
| loaner_issue_pending | BR-16 / BR-21 | pending при выдаче заказа или вторая выдача единицы |
| issue_already_resolved | BR-23 | повторное разрешение |
| invalid_deposit_action | BR-24 | не refund/apply |
| lost_comment_required | BR-26 | пустой comment при lost |
| loaner_not_repairing | | return-from-repair не из repairing |
| loaner_cannot_write_off | | списание из at_client/sold/written_off |
| order_overpay | BR-31 | apply_deposit сверх суммы заказа |
| order_closed | BR-20 | заказ закрыт |
| negative_deposit | BR-22 | deposit < 0 |
| insufficient_stock | BR-02 | own_stock без остатка |

---

## Замечания для API-слоя

- Вьюхи тонкие: только вызов сервисов (AR-01). Сериализаторы — форма запроса.
- Не открывать API `apply_deposit` — только из `resolve_return(apply)` / `resolve_exchange`.
- `Idempotency-Key` на issue / return / exchange / lost — по общим конвенциям.
- Сериализатор заказа: убрать TODO у `loaner_total`, отдавать из селектора.
- Transition: код `loaner_issue_pending` уже в workflow; проброс без изменения механизма.
- Обмен необратим: UI показывает последствия до подтверждения (из контрактных полей).
- TODO(слой 13): печать акта приёма-передачи и акта обмена.
- TODO(слой 12): единый сервис штрихкодов.
- TODO(слой 14): если отчёт выносится в reports — не дублировать контракт, ссылаться сюда.
