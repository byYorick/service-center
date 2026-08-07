# Контракт слоя 11 — Разборка доноров

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Сервисы бэкенда (уже есть): `apps.trade.services.teardown`
(`create_draft`, `update_draft`, `add_item`, `update_item`, `remove_item`, `delete_draft`,
`post`, `void`, `preview_allocation`, `compute_allocation`),
селектор `apps.trade.selectors.search_teardowns`.

Движения склада только через `warehouse.services.stock`
(`create_lot` / `receive` kind=`teardown_in`, `issue` kind=`teardown_out`,
`write_off` для неликвида) — AR-02. `document_ref`: `teardown:{id}`.
Партии снятых деталей: `source=teardown`, `source_ref=teardown:{id}`,
`condition=used`. Подменная единица-донор списывается через
`loaners.services.fund.write_off` → `written_off` (BR-38).

Акт разборки PDF — слой 13 (`TODO(слой 13)`).
Назначение прав группам — `TODO(слой 11 API)` data-миграция по образцу продаж.

---

## Перечисления

`teardown_status`: `draft`, `posted`, `voided`

`lot_condition` (созданных партий): `used`

`lot_source` (созданных партий): `teardown`

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| source_cost | для партии-донора: `source_lot.unit_cost`; для подмены: `acquired_cost + invested_cost` (фиксируется при создании черновика) |
| allocated_cost | доля `source_cost` пропорционально `estimated_value`; остаток округления — на позицию с наибольшей `estimated_value` (при равенстве — больший id) (BR-37) |
| unit_cost партии | `allocated_cost / quantity`, округление до копейки; у неликвида (`estimated_value=0`) — `"0.00"` |
| is_scrap | `estimated_value == 0` — позиция будет списана `write_off`, без себестоимости |

Фронтенд распределение не пересчитывает локально float’ом: для живого превью —
`GET .../allocation-preview/`. Сумма `allocated_cost` в ответе preview всегда равна
`source_cost`.

---

## Права

| Действие | Право (ориентир) |
| --- | --- |
| Список / карточка | `trade.view_teardown` (storekeeper, admin; receptionist — по решению API) |
| Создать / изменить черновик, позиции | `trade.add_teardown` / `change_teardown` (storekeeper, admin) |
| Удалить черновик | `trade.delete_teardown` (storekeeper, admin) |
| Провести | `trade.change_teardown` (storekeeper, admin) |
| Отменить проведение | `trade.void_document` (admin) |
| Себестоимость в ответе | `warehouse.view_cost` (BR-39) |

Точные codename и группы — зафиксировать во вьюхе + data-миграция.

---

## Эндпоинты

### GET /api/v1/teardowns/

Назначение: список разборок  
Право: `trade.view_teardown`

Query: `page`, `page_size`, `ordering` (`date`, `-date`, `id`, `-id`),
`status`, `date_from`, `date_to`, `source_lot`, `source_loaner_item`,
`search` (id, артикул/имя номенклатуры донора — на усмотрение API)

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| date | date | |
| status | string | teardown_status |
| source_lot | int\|null | |
| source_loaner_item | int\|null | |
| source_label | string | краткое имя донора (партия/подмена) |
| source_cost | string(decimal)\|null | только `view_cost` |
| items_count | int | |
| created_by | int | |
| created_by_name | string | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |

---

### POST /api/v1/teardowns/

Назначение: создать черновик разборки  
Право: `trade.add_teardown`

Тело (ровно одно из `source_lot` / `source_loaner_item`):
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| source_lot | int\|null | нет* | партия-донор на основном складе |
| source_loaner_item | int\|null | нет* | подменная единица (`in_fund` или `repairing`) |
| date | date | нет | по умолчанию сегодня |
| comment | string | нет | |

\*обязательно ровно одно из двух полей источника.

Ответ 201: карточка черновика (`items` пустой или отсутствует).  
`source_cost` фиксируется сервером при создании.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_source_xor | | оба источника или ни одного |
| 400 | teardown_source_empty | BR-38 | у партии нет остатка |
| 400 | teardown_loaner_unavailable | BR-38 | подмена не в фонде/ремонте |

---

### GET /api/v1/teardowns/{id}/

Назначение: карточка разборки с позициями  
Право: `trade.view_teardown`

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| date | date | |
| status | string | teardown_status |
| comment | string | |
| source_lot | int\|null | |
| source_lot_part_article | string\|null | |
| source_lot_part_name | string\|null | |
| source_loaner_item | int\|null | |
| source_loaner_inventory_no | string\|null | |
| source_cost | string(decimal)\|null | только `view_cost` |
| created_by | int | |
| created_by_name | string | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |
| items | array | см. позицию ниже |

Позиция `items[]`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| part | int | |
| part_article | string | |
| part_name | string | |
| quantity | string(decimal) | |
| estimated_value | string(decimal) | |
| allocated_cost | string(decimal)\|null | после проведения; только `view_cost` |
| lot | int\|null | созданная партия (после проведения) |
| lot_unit_cost | string(decimal)\|null | только `view_cost` |
| is_scrap | bool | `estimated_value == "0.00"` |

В карточке партии (`GET /api/v1/lots/{id}/`) при `source=teardown`:
| Поле | Тип | Описание |
| --- | --- | --- |
| teardown | int\|null | id документа разборки |
| teardown_source_lot | int\|null | донор-партия |
| teardown_source_loaner_item | int\|null | донор-подмена |

(`TODO(слой 11 API)`: расширить сериализатор партии; не трогать barcode — слой 12.)

---

### PATCH /api/v1/teardowns/{id}/

Назначение: изменить шапку черновика  
Право: `trade.change_teardown`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| date | date | нет | |
| comment | string | нет | |

Источник и `source_cost` после создания не меняются.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_draft | AR-08 | документ уже проведён/отменён |

---

### DELETE /api/v1/teardowns/{id}/

Назначение: удалить черновик  
Право: `trade.delete_teardown`

Ответ 204. Только `draft`.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_draft | AR-08 | не черновик |

---

### POST /api/v1/teardowns/{id}/items/

Назначение: добавить позицию  
Право: `trade.change_teardown`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| part | int | да | номенклатура снятой детали |
| quantity | string(decimal) | да | > 0 |
| estimated_value | string(decimal) | да | ≥ 0; `"0.00"` — неликвид |

Ответ 201: объект позиции (как в `items[]`).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_draft | AR-08 | не черновик |
| 400 | non_positive_quantity | | quantity ≤ 0 |
| 400 | negative_amount | | estimated_value < 0 |

---

### PATCH /api/v1/teardowns/{id}/items/{item_id}/

Назначение: изменить количество/оценку позиции черновика  
Право: `trade.change_teardown`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| quantity | string(decimal) | нет | > 0 |
| estimated_value | string(decimal) | нет | ≥ 0 |

Ответ 200: позиция.

---

### DELETE /api/v1/teardowns/{id}/items/{item_id}/

Назначение: удалить позицию черновика  
Право: `trade.change_teardown`

Ответ 204.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_draft | AR-08 | не черновик |
| 400 | teardown_item_mismatch | | позиция чужой разборки |

---

### GET /api/v1/teardowns/{id}/allocation-preview/

Назначение: расчёт распределения себестоимости до проведения  
Право: `trade.view_teardown` (+ `view_cost` для сумм)

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| source_cost | string(decimal) | |
| lines | array | |

Элемент `lines[]`:
| Поле | Тип | Описание |
| --- | --- | --- |
| item_id | int | |
| part_id | int | |
| quantity | string(decimal) | |
| estimated_value | string(decimal) | |
| allocated_cost | string(decimal) | |
| unit_cost | string(decimal) | будущая себестоимость единицы партии |
| is_scrap | bool | |

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_no_positive_estimate | BR-37 | source_cost > 0 и все оценки нулевые |

---

### POST /api/v1/teardowns/{id}/post/

Назначение: провести разборку  
Право: `trade.change_teardown`

Тело: пустое `{}` или отсутствует.

Ответ 200: полная карточка (как GET), статус `posted`.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_draft | AR-08 | уже проведена |
| 400 | teardown_empty | | нет позиций |
| 400 | teardown_source_empty | BR-38 | донор уже без остатка |
| 400 | teardown_loaner_unavailable | BR-38 | подмена недоступна |
| 400 | teardown_no_positive_estimate | BR-37 | нельзя распределить cost |

---

### POST /api/v1/teardowns/{id}/void/

Назначение: отменить проведённую разборку  
Право: `trade.void_document`

Тело:
| Поле | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| reason | string | да | причина отмены |

Ответ 200: карточка со статусом `voided`.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | teardown_not_posted | | не в статусе posted |
| 400 | teardown_void_reason_required | | пустая причина |
| 400 | teardown_lot_consumed | | снятая партия уже израсходована |
