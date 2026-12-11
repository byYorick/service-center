# Контракт слоя 09 — Продажи

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.trade.services.sales`
(`create_draft`, `add_item`, `post`, `void`, `create_return`),
селекторы `apps.trade.selectors` (`sale_totals`, `sale_items_total`, `sale_cost_total`,
`search_sales`).

Оплаты продажи: `apps.finance.services.payments.pay_sale` / `refund_sale`
(вид кассы `sale_revenue`, не `repair_revenue`).

Движения склада только через `warehouse.services.stock` (`issue` с `kind=sale_out`,
`receive` с `kind=sale_return`, AR-02). `document_ref`: `sale:{id}` /
`salereturn:{id}`.

Давальческая партия: `warehouse.services.consignment.assert_lot_sellable` →
`consignment_not_sellable` (BR-09).

Номер продажи: формат `ГОД-ННННН`, тот же `OrderNumberCounter`, что у заказ-нарядов.

`unit_cost`, `cost_total`, `margin` в ответе — только при праве `view_cost` (BR-39).
Без права поля отсутствуют или `null`.

Товарный чек PDF — заглушка, реализация в слое 13 (`TODO(слой 13)`).

---

## Перечисления

`sale_status`: `draft`, `posted`, `voided`

`payment_method`: `cash`, `card`, `transfer` — как в слое 08

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| items_total | Σ(quantity × price) по SaleItem |
| discount | скидка документа |
| total | items_total − discount |
| cost_total | Σ(quantity × unit_cost); до проведения unit_cost пуст → 0 |
| margin | total − cost_total |
| paid | Σ(advance, final) − Σ(refund) по Payment.sale |
| refunded | Σ(refund) |

Фронтенд суммы и маржу не пересчитывает. Источник — `sale_totals`.

Цена позиции по умолчанию: `lot.sale_price`, если задана, иначе `part.sale_price`.

---

## Права

| Действие | Право |
| --- | --- |
| Список / карточка | `trade.view_sale` (все роли) |
| Создать / изменить черновик, добавить позиции | `trade.add_sale` / `change_sale` (receptionist, admin) |
| Удалить черновик | `trade.delete_sale` (receptionist, admin) |
| Провести | `trade.change_sale` (receptionist, admin) |
| Отменить проведение | `trade.void_document` (admin) |
| Оформить возврат | `trade.add_salereturn` (receptionist, admin) |
| Себестоимость / маржа в ответе | `warehouse.view_cost` |

---

## Эндпоинты

### GET /api/v1/sales/

Назначение: список продаж  
Право: `trade.view_sale`

Query: `page`, `page_size`, `ordering` (`date`, `-date`, `number`, `-number`, `id`),
`search` (номер, имя/телефон клиента), `client`, `created_by` (сотрудник),
`status`, `date_from`, `date_to`

Ответ 200 включает `period_total` и `period_margin`, суммы по документам,
подходящим под фильтры, до пагинации. Без права `warehouse.view_cost`
`period_margin` равна `null`. Маржу после возвратов показывает отчёт
`gross-margin`.

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| number | string | `ГОД-ННННН` |
| date | date | |
| status | string | sale_status |
| client | int\|null | |
| client_name | string\|null | |
| discount | string(decimal) | |
| total | string(decimal) | |
| cost_total | string(decimal)\|null | только `view_cost` |
| margin | string(decimal)\|null | только `view_cost` |
| created_by | int | |
| created_by_name | string | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |
| items_count | int | |

---

### POST /api/v1/sales/

Назначение: создать черновик продажи  
Право: `trade.add_sale`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| client | int\|null | нет | розница без клиента |
| date | date | нет | по умолчанию сегодня |
| discount | string(decimal) | нет | ≥ 0, default `"0.00"` |
| comment | string | нет | |

Ответ 201: карточка черновика (без позиций или с пустым `items`).

Вызов: `sales.create_draft(...)`.

---

### GET /api/v1/sales/{id}/

Назначение: карточка продажи  
Право: `trade.view_sale`

Ответ 200 — поля списка плюс:
| Поле | Тип | Описание |
| --- | --- | --- |
| comment | string | |
| items | list | позиции |
| payments | list | оплаты/возвраты (кратко) |
| returns | list | возвраты (кратко: id, date, items) |

Элемент `items`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| lot | int | |
| lot_barcode | string | |
| part | int | |
| part_article | string | |
| part_name | string | |
| condition | string | состояние партии |
| quantity | string(decimal) | |
| price | string(decimal) | |
| unit_cost | string(decimal)\|null | только `view_cost`; до post — null |
| line_total | string(decimal) | quantity × price |
| line_cost | string(decimal)\|null | только `view_cost` |
| line_margin | string(decimal)\|null | только `view_cost` |

---

### PATCH /api/v1/sales/{id}/

Назначение: изменить черновик (клиент, скидка, комментарий, дата)  
Право: `trade.change_sale`  
Только `status=draft` (AR-08) → иначе `sale_not_draft`.

Тело (все поля опциональны): `client`, `date`, `discount`, `comment`.

Примечание для API: сервис `update_draft` в уровне 2 не выделен — реализовать тонкую
обёртку над полями модели в черновике или добавить в сервис при API-слое
(`TODO(слой 09 API)`).

---

### DELETE /api/v1/sales/{id}/

Назначение: удалить черновик  
Право: `trade.delete_sale`  
Только draft. Проведённый — через void (BR-41).

---

### POST /api/v1/sales/{id}/items/

Назначение: добавить позицию(и) в черновик  
Право: `trade.change_sale`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| lot | int | * | партия; XOR с part |
| part | int | * | номенклатура → FIFO (BR-04) |
| quantity | string(decimal) | да | > 0 |
| price | string(decimal) | нет | иначе lot.sale_price \|\| part.sale_price |

`*` — ровно одно из `lot` / `part`.

Без `lot` сервис может создать несколько `SaleItem` (разбиение FIFO).

Ответ 201: созданная позиция или список позиций (`{count, results}`).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | consignment_not_sellable | BR-09 | давальческая партия |
| 400 | lot_or_part_required | | нет lot и part |
| 400 | insufficient_stock | BR-02/04 | нехватка по FIFO |
| 400 | sale_not_draft | AR-08 | не черновик |
| 400 | non_positive_quantity | | quantity ≤ 0 |

---

### DELETE /api/v1/sales/{id}/items/{item_id}/

Назначение: удалить позицию черновика  
Право: `trade.change_sale`  
Только draft. Сервис удаления позиции при API при необходимости
(`TODO(слой 09 API)`).

---

### POST /api/v1/sales/{id}/post/

Назначение: провести продажу атомарно (BR-34)  
Право: `trade.change_sale`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| method | string | да | payment_method |

Атомарно: `sale_out` по партиям, фиксация `unit_cost` (BR-35), Payment +
`sale_revenue` / in на сумму `total`. Любая ошибка откатывает всё.

Ответ 200/201: карточка проведённой продажи.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | sale_empty | | нет позиций |
| 400 | sale_not_draft | AR-08 | уже проведена/отменена |
| 400 | discount_exceeds_total | | скидка > items_total |
| 400 | insufficient_stock | BR-02 | нехватка на складе к моменту post |
| 400 | consignment_not_sellable | BR-09 | | 

---

### POST /api/v1/sales/{id}/void/

Назначение: отменить проведённую продажу  
Право: `trade.void_document`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| reason | string | нет | комментарий обратной кассовой операции |

Обратные движения `sale_return` + `cash.reverse` по оплате продажи.

Ошибки: `sale_not_posted`, `sale_has_returns`.

---

### POST /api/v1/sales/{id}/returns/

Назначение: возврат от покупателя (BR-36)  
Право: `trade.add_salereturn`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| items | list | да | ≥ 1 |
| method | string | да | способ возврата денег |
| comment | string | нет | |

Элемент `items`:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| sale_item | int | да | id позиции продажи |
| quantity | string(decimal) | да | > 0, ≤ остаток к возврату |

Движения `sale_return` по исходным партиям с `unit_cost` позиции продажи;
Payment `refund` + `sale_revenue` / out (доля скидки документа пропорциональна
возвращаемой выручке).

Ответ 201: объект возврата с позициями.

Ошибки: `sale_not_posted`, `sale_return_empty`, `sale_item_mismatch`,
`return_exceeds_sold` (BR-36), `refund_exceeds_paid`.

---

### GET /api/v1/sales/{id}/receipt.pdf/

Ссылка на товарный чек PDF для клиентов старого API. Требуется право
`trade.view_sale`. Ответ `302` ведёт на `/api/v1/documents/sale_receipt/{id}.pdf`.

---

## Ошибки (сводка)

| code | rule | Когда |
| --- | --- | --- |
| consignment_not_sellable | BR-09 | давальческая в продажу |
| sale_not_draft | AR-08 | правка/проведение не-черновика |
| sale_not_posted | | void/return не по проведённой |
| sale_empty | | post без позиций |
| sale_has_returns | | void при наличии возвратов |
| return_exceeds_sold | BR-36 | quantity возврата слишком велик |
| discount_exceeds_total | | скидка > суммы позиций |
| insufficient_stock | BR-02 | нехватка остатка |
| lot_or_part_required | | нет lot и part |
| non_positive_quantity | | |
| refund_exceeds_paid | BR-36 | |

---

## Замечания для API-слоя

- Вьюхи тонкие: только вызов сервисов (AR-01).
- `Idempotency-Key` на post / void / returns — по общим конвенциям.
- Сканер на фронте шлёт `lot` (штрихкод → id партии); FIFO — когда выбран `part`.
- Маржа и `unit_cost` скрывать без `view_cost` (BR-39), не отдавать и не маскировать
  нулём без явного решения.
- Не создавать `CashTransaction` / `StockMovement` во вьюхах.
- Payment XOR: ровно одно из `order` | `sale` (constraint `finance_payment_order_xor_sale`).
