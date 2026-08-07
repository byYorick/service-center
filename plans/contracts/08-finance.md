# Контракт слоя 08 — Касса и оплаты

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги — `string(decimal)`. Списки: `page`, `page_size`
(по умолчанию 25, максимум 200), `ordering`, `search`, фильтры. Ответ списка:
`{count, next, previous, results}`.

Сервисы бэкенда (уже есть):

- `apps.finance.services.cash` — `register`, `reverse`, `balance`, `revenue`,
  `deposits_on_hand`, `shift_report`
- `apps.finance.services.payments` — `pay_order`, `refund_order`, `apply_deposit`
  (`apply_deposit` вызывают слои 09/10; API продаж/подмены здесь не описывается)
- селекторы заказа: `order_paid`, `order_deposit_applied`, `order_debt`, `order_money`
  (BR-19)

Кассовые операции создаются только через `cash.register` / `cash.reverse`.
Проведённые записи не обновляются и не удаляются (BR-33): нет PATCH/DELETE.

Поле заказа: `issued_with_debt` (в плане 08 — `closed_with_debt`; в коде и контракте 06
закреплено `issued_with_debt`). Право: `orders.close_order_with_debt` (admin).

Закупка: `Purchase.cash_transaction` — FK на `finance.CashTransaction` (замена stub).

---

## Перечисления

`cash_direction`: `in`, `out`

`cash_kind`: `repair_revenue`, `sale_revenue`, `deposit_in`, `deposit_out`,
`deposit_applied`, `purchase_expense`, `other_in`, `other_out`

`payment_method`: `cash`, `card`, `transfer`

`payment_kind`: `advance`, `final`, `deposit_applied`, `refund`

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| paid | Σ(advance, final) − Σ(refund) |
| deposit_applied | Σ(Payment.kind=deposit_applied) |
| debt | total − paid − deposit_applied (BR-19) |
| revenue | Σ repair_revenue + sale_revenue по направлению (BR-29) |
| deposits_on_hand | deposit_in − deposit_out − deposit_applied (BR-28) |
| balance | приходы − расходы кассы, без deposit_applied (физическая наличность) |

Фронтенд суммы и долг не пересчитывает.

---

## Права

| Действие | Право |
| --- | --- |
| Список / карточка кассы | аутентифицированный (admin, receptionist; storekeeper — по решению API) |
| Приём оплаты / возврат по заказу | `orders.change_repairorder` (receptionist, admin) |
| Ручной приход/расход | только admin |
| reverse кассовой операции | admin (`trade.void_document` или отдельное — зафиксировать во вьюхе) |
| Выдача с долгом | `orders.close_order_with_debt` (admin) + флаг в transition |
| Отчёт за смену | как журнал кассы |

---

## Эндпоинты

### GET /api/v1/orders/{id}/payments/

Назначение: список оплат заказа  
Право: как у карточки заказа (BR-40)

Ответ 200 — `{count, results}` (пагинация по общим правилам или без next при малом объёме):
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| amount | string(decimal) | всегда > 0 |
| method | string | payment_method |
| kind | string | payment_kind |
| cash_transaction_id | int | 1:1 (BR-30) |
| user | int | |
| user_name | string | |
| created_at | datetime | |

---

### POST /api/v1/orders/{id}/payments/

Назначение: принять оплату (аванс / доплата)  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| amount | string(decimal) | да | > 0 |
| method | string | да | payment_method |
| kind | string | да | `advance` или `final` |
| comment | string | нет | в кассовую проводку |

Атомарно: Payment + CashTransaction `repair_revenue` / `in` (BR-30).  
Проверка: paid + deposit_applied + amount ≤ total (BR-31).

Ответ 201: элемент оплаты + актуальные `paid`, `deposit_applied`, `debt` заказа
(или полная карточка заказа — на усмотрение API, предпочтительно объект оплаты и
блок сумм).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | order_overpay | BR-31 | сумма превышает долг/итог |
| 400 | non_positive_amount | BR-31 | amount ≤ 0 |
| 400 | invalid_payment_kind | | kind не advance/final |
| 400 | invalid_payment_method | | неизвестный method |
| 400 | order_closed | BR-20 | заказ закрыт (если сервис запретит) |

---

### POST /api/v1/orders/{id}/refund/

Назначение: возврат клиенту  
Право: receptionist, admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| amount | string(decimal) | да | > 0, ≤ paid |
| method | string | да | |
| reason | string | нет | комментарий проводки |

Payment `kind=refund` + CashTransaction `repair_revenue` / `out`.

Ответ 201: оплата-возврат + обновлённые суммы.

Ошибки: `refund_exceeds_paid` (BR-31), `non_positive_amount`.

---

### Расширение POST /api/v1/orders/{id}/transition/

При `to_status=issued` дополнительно:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| issued_with_debt | bool | нет | явная отметка выдачи с долгом (BR-17) |
| comment | string | да* | *обязателен при issued_with_debt=true |

Предусловие `check_no_outstanding_debt`: при долге > 0 без права/флага →
`outstanding_debt` (BR-17). С правом `close_order_with_debt` и флагом — заказ
получает `issued_with_debt=true`.

В карточке заказа поля уже есть: `paid`, `deposit_applied`, `debt`, `issued_with_debt`.

---

### GET /api/v1/cash/

Назначение: журнал кассовых операций  
Право: см. таблицу прав

Query: `page`, `page_size`, `ordering` (`created_at`, `-created_at`, `id`),
`kind`, `method`, `direction`, `date_from`, `date_to` (по `created_at`),
`document_ref` (icontains)

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| direction | string | |
| kind | string | |
| amount | string(decimal) | |
| method | string | |
| document_ref | string | |
| user | int | |
| user_name | string | |
| created_at | datetime | |
| comment | string | |
| reverses_id | int\|null | исходная операция при reverse |
| payment_id | int\|null | если проводка от оплаты |

---

### POST /api/v1/cash/manual/

Назначение: прочий приход / расход  
Право: только admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| direction | string | да | `in` / `out` |
| kind | string | да | `other_in` или `other_out` (согласовано с direction) |
| amount | string(decimal) | да | > 0 |
| method | string | да | |
| comment | string | да | основание |
| document_ref | string | нет | по умолчанию `manual:{id}` после создания — или `manual` + comment |

Вызов `cash.register`. Ответ 201: кассовая операция.

---

### POST /api/v1/cash/{id}/reverse/

Назначение: обратная проводка (BR-33)  
Право: admin

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| reason | string | нет | комментарий обратной операции |

Ответ 201: новая операция с `reverses_id` = исходная. Исходная не меняется.

Ошибки: `cash_already_reversed` (BR-33).

---

### GET /api/v1/reports/cash-shift/

Назначение: отчёт за смену  
Право: как журнал кассы

Query: `date_from`, `date_to` (обязательны или default = текущий календарный день)

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| revenue | string(decimal) | BR-29 |
| revenue_by_kind | object | `{repair_revenue, sale_revenue}` |
| revenue_by_method | object | `{cash, card, transfer}` |
| deposits_on_hand | string(decimal) | отдельно от выручки (BR-28) |
| expenses | string(decimal) | purchase_expense + other_out |
| other_in | string(decimal) | |
| balance | string(decimal) | |

Источник: `cash.shift_report(period=...)`.

---

## Ошибки (сводка)

| code | rule | Когда |
| --- | --- | --- |
| order_overpay | BR-31 | оплата/зачёт сверх суммы заказа |
| refund_exceeds_paid | BR-31 | возврат > paid |
| non_positive_amount | BR-31 | amount ≤ 0 |
| outstanding_debt | BR-17 | выдача при долге без права/флага |
| cash_already_reversed | BR-33 | повторный reverse |
| invalid_payment_kind | | |
| invalid_payment_method | | |
| invalid_cash_kind | | |
| invalid_cash_direction | | |

---

## Замечания для API-слоя

- Вьюхи тонкие: только вызов сервисов (AR-01).
- `apply_deposit` API в этом слое не открывать — вызов из loaners/sales (слои 09/10).
- `Idempotency-Key` на payments / refund / reverse — по общим конвенциям.
- Сериализатор заказа: `paid`, `deposit_applied`, `debt` уже через селекторы.
- Transition: пробросить `issued_with_debt` в `orders.transition(**context)`.
- Закупки: `cash_transaction_id` в ответе — id FK (как раньше), модель персистентная.
