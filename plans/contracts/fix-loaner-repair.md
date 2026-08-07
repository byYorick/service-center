# Контракт: ремонт подменной единицы (fix §5)

Документ `LoanerRepair` заменяет ручной `invested_cost` в `return_from_repair`.
Эндпоинты `send_to_repair` / `return_from_repair` с ручной суммой **устаревают** и
удаляются при реализации (или становятся тонкими обёртками над этим документом —
предпочтительно удалить).

Спецификация: BR-27, BR-46, BR-45, `docs/03-domain-model.md`.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`.
Движения склада — только `warehouse.services.stock` (AR-02).
`document_ref` движений: `loanerrepair:{id}` (AR-26).

Сервисы (целевые): `apps.loaners.services.repairs`
(`create_draft`, `add_part`, `add_work`, `remove_part`, `remove_work`, `post`, `void`,
`delete_draft`).

---

## Перечисления

`loaner_repair_status`: `draft`, `posted`, `voided`

---

## Что считает сервер

| Поле | Формула |
| --- | --- |
| parts_cost | Σ(quantity × unit_cost) по LoanerRepairPart; до проведения unit_cost из партии |
| works_cost | Σ(quantity × price) по LoanerRepairWork |
| cost_total | parts_cost + works_cost |

Фронтенд суммы не пересчитывает. `invested_cost` единицы меняется только в `post` / `void`.

---

## Права

| Действие | Право (ориентир) |
| --- | --- |
| Список / карточка | storekeeper, admin |
| Черновик CRUD, позиции | storekeeper, admin |
| Провести / отменить | storekeeper, admin (`void` — admin или storekeeper по матрице слоя 15) |
| Себестоимость в ответе | `view_cost` (BR-39) |

---

## Жизненный цикл и состояние единицы

| Событие | `LoanerItem.state` | `invested_cost` | Склад |
| --- | --- | --- | --- |
| create_draft | → `repairing` | без изменений | нет |
| delete_draft | → `in_fund` | без изменений | нет |
| post | → `in_fund` | += `cost_total` | `write_off` по позициям |
| void (posted) | остаётся `in_fund` | -= `cost_total` | обратные движения |

Выдача единицы в `repairing` запрещена (BR-21, BR-46) → `loaner_item_not_in_fund`.
Одновременно у единицы не больше одного черновика/проведённого незакрытого ремонта:
новый draft, пока есть другой `draft` или логический конфликт — `repair_already_open`.

---

## Эндпоинты

### GET /api/v1/loaner-repairs/

Назначение: список документов ремонта подмены  
Право: см. таблицу

Query: `page`, `page_size`, `ordering` (`-created_at`, `status`), `search`,
`status`, `item`, `item_inventory_no`

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| status | string | |
| item | int | |
| item_inventory_no | string | |
| cost_total | string(decimal) | только при `view_cost` |
| created_at | datetime | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |

---

### POST /api/v1/loaner-repairs/

Назначение: создать черновик ремонта (единица → `repairing`)  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| item | int | да | единица в `in_fund` |
| note | string | нет | |

Ответ 201: полная карточка (status=`draft`).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | loaner_item_not_in_fund | BR-21 | state ≠ `in_fund` |
| 400 | repair_already_open | BR-46 | уже есть draft по этой единице |

---

### GET /api/v1/loaner-repairs/{id}/

Назначение: карточка с позициями и работами  
Право: storekeeper, admin

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| status | string | |
| item | int | + `item_inventory_no`, `item_state` |
| note | string | |
| parts | list | см. позицию |
| works | list | см. работу |
| parts_cost | string(decimal) | view_cost |
| works_cost | string(decimal) | view_cost |
| cost_total | string(decimal) | view_cost |
| created_at | datetime | |
| posted_at | datetime\|null | |
| voided_at | datetime\|null | |
| created_by | int | |

Позиция `parts[]`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| lot | int | |
| part_article | string | |
| part_name | string | |
| quantity | string(decimal) | |
| unit_cost | string(decimal)\|null | после post; до — preview из партии при view_cost |

Работа `works[]`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| work_type | int | |
| work_type_name | string | |
| quantity | string(decimal) | |
| price | string(decimal) | стоимость вложения |

---

### PATCH /api/v1/loaner-repairs/{id}/

Назначение: изменить `note` черновика  
Право: storekeeper, admin

Только `status=draft`. Иначе `repair_not_draft`.

---

### DELETE /api/v1/loaner-repairs/{id}/

Назначение: удалить черновик; единица → `in_fund`  
Право: storekeeper, admin

Только draft (BR-41). Posted — через void.

Ошибки: `repair_not_draft`.

---

### POST /api/v1/loaner-repairs/{id}/parts/

Назначение: добавить списание партии в черновик  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| lot | int | да | партия собственности сервиса |
| quantity | string(decimal) | да | > 0 |

Ответ 201: объект позиции.

Ошибки: `repair_not_draft`, `insufficient_stock` (BR-02), `consignment_not_allowed`
(давальческие нельзя списывать в ремонт фонда).

---

### DELETE /api/v1/loaner-repairs/{id}/parts/{part_id}/

Назначение: убрать позицию из черновика  
Право: storekeeper, admin

Только draft.

---

### POST /api/v1/loaner-repairs/{id}/works/

Назначение: добавить работу (вложение) в черновик  
Право: storekeeper, admin

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| work_type | int | да | |
| quantity | string(decimal) | нет | default `"1"` |
| price | string(decimal) | нет | default цена `WorkType`; стоимость вложения |

Ответ 201: объект работы.

Ошибки: `repair_not_draft`, `negative_amount`.

---

### DELETE /api/v1/loaner-repairs/{id}/works/{work_id}/

Назначение: убрать работу из черновика  
Право: storekeeper, admin

Только draft.

---

### POST /api/v1/loaner-repairs/{id}/post/

Назначение: провести документ  
Право: storekeeper, admin

Атомарно (AR-05, AR-07):

1. `select_for_update` на единицу и затрагиваемые партии.
2. Списание каждой позиции через `stock` (`kind=write_off`, `document_ref=loanerrepair:{id}`),
   фиксация `unit_cost` на позиции.
3. `item.invested_cost += cost_total`.
4. `item.state = in_fund`.
5. `status = posted`, `posted_at = now`.

Документ без позиций и без работ допускается только если явно согласовано; по умолчанию
ошибка `repair_empty` (нужна хотя бы одна позиция или работа).

Ответ 200: карточка `posted`.

Ошибки: `repair_not_draft`, `repair_empty`, `insufficient_stock` (BR-02),
`loaner_item_state_conflict` (единица не в `repairing`).

---

### POST /api/v1/loaner-repairs/{id}/void/

Назначение: отменить проведение  
Право: admin (или storekeeper — по матрице)

Атомарно:

1. Обратные движения по `document_ref=loanerrepair:{id}`.
2. `item.invested_cost -= cost_total` (не ниже нуля — иначе `invested_cost_underflow`).
3. `item.state` остаётся `in_fund`.
4. `status = voided`, `voided_at = now`.

Ответ 200: карточка `voided`.

Ошибки: `repair_not_posted`, `invested_cost_underflow`.

---

## Устаревающие эндпоинты слоя 10

| Было | Статус |
| --- | --- |
| `POST /api/v1/loaner-items/{id}/send-to-repair/` | удалить; замена — `POST /loaner-repairs/` |
| `POST /api/v1/loaner-items/{id}/return-from-repair/` с `invested_cost` | удалить; замена — `POST .../post/` |

Контракт `plans/contracts/10-loaners.md` в части этих двух actions считать
superseded этим файлом.
