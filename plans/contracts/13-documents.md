# Контракт слоя 13 — Документы PDF

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинта и маппинг типов
для параллельной работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`.

Сервисы бэкенда (уже есть):

- `apps.documents.services.render` — `render(template_name, context) -> bytes`,
  `render_document(document_type, object_id, …) -> bytes` (единственная точка WeasyPrint, AR-19)
- `apps.documents.services.context` — сборщики контекста по виду документа;
  суммы только из селекторов слоёв 06–11 (`order_totals` / `order_money`, `sale_totals`,
  `client_consignment_report`, …)
- `apps.documents.services.formatting` — деньги цифрами/прописью, даты, склонение единиц
- `apps.documents.models.DocumentType` — перечисление типов
- `apps.documents.models.CLOSURE_DOCUMENT_TYPE` /
  `suggested_document_type(closure_type=…)` — документ при закрытии заказа

Ответ — бинарный PDF (`application/pdf`), не JSON.
`Content-Disposition: inline; filename="<type>-<id>.pdf"` — открытие в просмотрщике браузера.

---

## Перечисления

`document_type`:

| Значение | Формат | Объект `id` |
| --- | --- | --- |
| `acceptance_receipt` | A5 | заказ-наряд |
| `work_act` | A4 | заказ-наряд |
| `loaner_issue_act` | A4 | выдача подмены (`LoanerIssue`) |
| `loaner_return_act` | A4 | выдача подмены (исход `returned`) |
| `exchange_act` | A4 | выдача подмены (исход `exchanged`) |
| `sale_receipt` | A5 | продажа |
| `sale_return_waybill` | A5 | возврат продажи (`SaleReturn`) |
| `consignment_usage_report` | A4 | клиент (+ query периода) |
| `client_stock_reconciliation` | A4 | инвентаризация склада клиента |
| `teardown_act` | A4 | разборка |

Маппинг `closure_type` → предлагаемый документ (кнопка при закрытии / выдаче):

| `closure_type` | `document_type` |
| --- | --- |
| `repair` | `work_act` |
| `exchange` | `exchange_act` |
| `declined` | — (не предлагать автоматически) |
| `irreparable` | — (не предлагать автоматически) |
| пусто | — |

Источник: `CLOSURE_DOCUMENT_TYPE` / `suggested_document_type`. Приёмщик не выбирает вид вручную.

---

## Права

Проверка на сервере: доступ к PDF = доступ к объекту-основанию (AR-16).
Недоступный объект → 404 (как в queryset), не «пустой» документ.

| Тип | Кто может получить PDF |
| --- | --- |
| `acceptance_receipt`, `work_act` | роли с доступом к заказу; мастер — только свои (BR-40) |
| `loaner_issue_act`, `loaner_return_act`, `exchange_act` | роли с доступом к выдаче / заказу выдачи |
| `sale_receipt`, `sale_return_waybill` | admin, storekeeper, receptionist (как продажи) |
| `consignment_usage_report` | admin, storekeeper (как отчёт давальческих) |
| `client_stock_reconciliation` | admin, storekeeper (инвентаризация склада клиента) |
| `teardown_act` | admin, storekeeper (как разборки) |

Себестоимость в акте разборки и подобных формах — по праву `view_cost` (BR-39):
без права поля с/с в PDF не включаются либо маскируются (решение API-уровня).
В сервисном контексте с/с доступна всегда; фильтрация — во view.

Точные codename — при реализации API; при необходимости data-миграция групп.

---

## Эндпоинты

### GET /api/v1/documents/{type}/{id}.pdf

Назначение: сформировать и отдать PDF печатной формы  
Право: см. таблицу выше; объект должен быть доступен пользователю

Path:
| Параметр | Тип | Описание |
| --- | --- | --- |
| type | string | `document_type` |
| id | int | идентификатор объекта-основания (см. таблицу типов) |

Query (только для `consignment_usage_report`):
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| date_from | datetime | нет | начало периода |
| date_to | datetime | нет | конец периода |
| warehouse | int | нет | склад клиента / зона давальческих |

Ответ 200:
- `Content-Type: application/pdf`
- `Content-Disposition: inline; filename="<type>-<id>.pdf"`
- тело — байты PDF

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | unknown_document_type | | неизвестный `type` |
| 400 | not_client_warehouse | | сверка не для склада клиента (если валидировать на API) |
| 404 | not_found | | объект не найден или нет прав на него |
| 403 | permission_denied | | аутентифицирован, но роль не допускает тип |

Для `loaner_return_act` / `exchange_act` API может дополнительно требовать соответствующий
`resolution` (`returned` / `exchanged`); иначе 400 с кодом `invalid_document_state`
(уточняется на уровне API).

---

## Что считает сервер (не пересчитывать на клиенте)

Цифры в PDF совпадают с полями карточки API того же объекта:

| Документ | Поля из селекторов |
| --- | --- |
| `work_act` | `works_total`, `parts_total`, `loaner_total`, `discount`, `total`, `paid`, `deposit_applied`, `debt` (`order_totals` / `order_money`) |
| `sale_receipt` | `items_total`, `discount`, `total` (`sale_totals`) |
| `exchange_act` | `exchange_price` с единицы, `deposit_amount`, `order_total` / `paid` / `debt` / `deposit_applied` |
| `consignment_usage_report` | агрегаты `client_consignment_report` |
| `teardown_act` | `source_cost`, `estimated_value`, `allocated_cost` с позиций разборки |
| `client_stock_reconciliation` | `expected_quantity`, `actual_quantity`, `difference` строк инвентаризации |

Давальческие позиции в `work_act` печатаются справочно с ценой `"0.00"` и складом списания;
в `parts_total` / итог не входят (BR-11, BR-18).

---

## UI (уровень API∥фронт)

- Кнопки печати в карточках: заказ, продажа, выдача подмены, разборка, отчёты по клиенту.
- При закрытии заказа с `closure_type=repair|exchange` предложить PDF по таблице маппинга.
- Печать — открытие URL документа в новой вкладке / `window.open` (inline PDF).

TODO(слой 13 API): views + urls + права.  
TODO(слой 13 фронт): кнопки печати и предложение документа при закрытии.
