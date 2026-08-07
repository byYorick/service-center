# Контракт слоя 03 — Справочники

Уровень API ещё не реализован. Контракт фиксирует форму эндпоинтов для параллельной
работы субагентов API и фронтенда.

Базовый префикс: `/api/v1/`. Деньги и количества — `string(decimal)`. Списки:
`page`, `page_size` (по умолчанию 25, максимум 200), `ordering`, `search`, фильтры.
Ответ списка: `{count, next, previous, results}`.

Удаление справочников с `is_active` — деактивация (`DELETE` → `is_active=false`),
кроме администратора (может выполнить жёсткое удаление при отсутствии ссылок, PROTECT).
Параметр `include_inactive=true` — только для ролей с правом видеть неактивные
(администратор; иначе 403).

Права (ориентир для пермишенов следующего уровня): все аутентифицированные роли
читают справочники; изменение — `receptionist`/`storekeeper`/`admin` по ресурсу;
склады сервиса (`kind != client`) не создаются и не удаляются через API клиентских
складов (только просмотр/правка имени и адреса администратором).

Сервисы бэкенда (уже есть): `apps.clients.services.*`, `apps.warehouse.services.catalog`,
`apps.orders.services.work_types`, `apps.trade.services.suppliers`,
`apps.common.services.company_settings`.

---

## Перечисления

`client_kind`: `person`, `organization`

`warehouse_kind`: `service_main`, `loaner_fund`, `exchange_fund`, `consignment_zone`, `client`

---

## Эндпоинты

### GET /api/v1/clients/

Назначение: список клиентов  
Право: аутентифицированный пользователь

Query: `page`, `page_size`, `ordering` (`name`, `-name`, `created_at`, `phone`),
`search` (имя, телефон, ИНН), `kind`, `is_active`, `include_inactive`

Ответ 200 — элемент `results`:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | идентификатор |
| kind | string | `person` / `organization` |
| name | string | ФИО или наименование |
| phone | string | нормализованный `+7…` |
| email | string | |
| inn | string | |
| legal_address | string | |
| note | string | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/clients/

Назначение: создать клиента  
Право: receptionist, admin (и storekeeper при необходимости UI)

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| kind | string | да | `person` / `organization` |
| name | string | да | |
| phone | string | нет | нормализуется на сервере |
| email | string | нет | |
| inn | string | да для organization | |
| legal_address | string | нет | |
| note | string | нет | |
| is_active | bool | нет | по умолчанию true |

Ответ 201: объект клиента (как в списке).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | organization_inn_required | | организация без ИНН |
| 400 | validation_error | | прочие поля |

---

### GET /api/v1/clients/{id}/

Назначение: карточка клиента  
Право: аутентифицированный  
Ответ 200: объект клиента.  
Ошибки: 404.

---

### PATCH /api/v1/clients/{id}/

Назначение: изменить клиента  
Право: как POST  
Запрос: частичный набор полей POST.  
Ответ 200: объект клиента.  
Ошибки: как POST + 404.

---

### DELETE /api/v1/clients/{id}/

Назначение: деактивировать клиента (`is_active=false`)  
Право: receptionist/admin; жёсткое удаление — только admin  
Ответ 204.  
Ошибки: 404; 403 без прав.

---

### GET /api/v1/clients/{id}/warehouses/

Назначение: склады клиента (`kind=client`)  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering`, `search` (name, code), `is_active`, `include_inactive`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| kind | string | всегда `client` |
| client_id | int | |
| name | string | |
| code | string | |
| address | string | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/clients/{id}/warehouses/

Назначение: создать склад клиента  
Право: receptionist, admin  

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| name | string | да | |
| code | string | нет | |
| address | string | нет | |
| is_active | bool | нет | |

`kind` всегда `client`, `client` берётся из URL.

Ответ 201: объект склада.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | warehouse_client_required | | внутренняя/некорректная привязка |
| 404 | | | клиент не найден |

---

### PATCH /api/v1/clients/{id}/warehouses/{warehouse_id}/

Назначение: изменить склад клиента  
Право: receptionist, admin  
Запрос: `name`, `code`, `address`, `is_active`.  
Ответ 200. Ошибки: 404 если склад не принадлежит клиенту.

---

### DELETE /api/v1/clients/{id}/warehouses/{warehouse_id}/

Назначение: деактивировать склад клиента  
Право: receptionist/admin; жёсткое удаление — admin  
Ответ 204.

---

### GET /api/v1/clients/{id}/devices/

Назначение: оборудование клиента  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering`, `search` (brand, model, serial_number),
`is_active`, `include_inactive`, `site`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| client_id | int | |
| site_id | int\|null | объект эксплуатации (склад клиента) |
| kind | string | тип техники |
| brand | string | |
| model | string | |
| serial_number | string | |
| note | string | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/clients/{id}/devices/

Назначение: добавить оборудование  
Право: receptionist, admin  

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| kind | string | да | тип |
| brand | string | нет | |
| model | string | нет | |
| serial_number | string | нет | |
| site_id | int\|null | нет | склад этого клиента |
| note | string | нет | |
| is_active | bool | нет | |

Ответ 201: объект устройства.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | device_site_mismatch | | site не принадлежит клиенту |

---

### PATCH /api/v1/clients/{id}/devices/{device_id}/

Назначение: изменить оборудование  
Право: receptionist, admin  
Запрос: частичный набор POST.  
Ответ 200.

---

### DELETE /api/v1/clients/{id}/devices/{device_id}/

Назначение: деактивировать оборудование  
Право: receptionist/admin; жёсткое удаление — admin  
Ответ 204.

---

### GET /api/v1/devices/

Назначение: общий список оборудования (поиск по серийнику и т.п.)  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering`, `search` (kind, brand, model, serial_number),
`client`, `is_active`, `include_inactive`

Ответ 200: те же поля, что у устройства выше (+ `client` краткий объект опционально во вложенном сериализаторе: `id`, `name`).

---

### GET /api/v1/devices/{id}/

Назначение: карточка оборудования  
Ответ 200. Ошибки: 404.

---

### PATCH /api/v1/devices/{id}/

Назначение: изменить оборудование (альтернатива nested)  
Право: receptionist, admin  
Запрос/ответ как у nested PATCH.

---

### DELETE /api/v1/devices/{id}/

Назначение: деактивировать  
Ответ 204.

---

### GET /api/v1/part-categories/

Назначение: дерево/список категорий номенклатуры  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering`, `search` (name), `parent`, `parent__isnull`,
`is_active`, `include_inactive`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| name | string | |
| parent_id | int\|null | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/part-categories/

Назначение: создать категорию  
Право: storekeeper, admin  

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| name | string | да | |
| parent_id | int\|null | нет | |
| is_active | bool | нет | |

Ответ 201.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | category_parent_self | | parent = self (на update) |

---

### GET /api/v1/part-categories/{id}/

### PATCH /api/v1/part-categories/{id}/

### DELETE /api/v1/part-categories/{id}/

Деактивация; жёсткое удаление — admin при отсутствии детей и деталей (PROTECT).

---

### GET /api/v1/parts/

Назначение: номенклатура  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering` (`article`, `name`, `sale_price`),
`search` (article, name), `category`, `is_active`, `include_inactive`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| category_id | int\|null | |
| category_name | string\|null | read-only, для списка |
| article | string | уникальный |
| name | string | |
| unit | string | ед. изм. |
| sale_price | string(decimal) | |
| min_stock | string(decimal) | порог подсветки |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/parts/

Назначение: создать позицию  
Право: storekeeper, admin  

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| article | string | да | |
| name | string | да | |
| category_id | int\|null | нет | |
| unit | string | нет | по умолчанию `шт` |
| sale_price | string(decimal) | нет | |
| min_stock | string(decimal) | нет | |
| is_active | bool | нет | |

Ответ 201.

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | article_taken | | артикул занят |
| 400 | negative_price | | цена < 0 |
| 400 | negative_min_stock | | min_stock < 0 |

---

### GET /api/v1/parts/{id}/

### PATCH /api/v1/parts/{id}/

### DELETE /api/v1/parts/{id}/

Деактивация; жёсткое удаление — admin.

---

### GET /api/v1/work-types/

Назначение: виды работ (прайс услуг)  
Право: аутентифицированный  

Query: `page`, `page_size`, `ordering`, `search` (name, category), `category`,
`is_active`, `include_inactive`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| name | string | |
| price | string(decimal) | |
| default_duration | int | минуты |
| category | string | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/work-types/

Назначение: создать вид работ  
Право: receptionist, admin  

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| name | string | да | |
| price | string(decimal) | нет | |
| default_duration | int | нет | |
| category | string | нет | |
| is_active | bool | нет | |

Ответ 201.  
Ошибки: `negative_price`.

---

### GET /api/v1/work-types/{id}/

### PATCH /api/v1/work-types/{id}/

### DELETE /api/v1/work-types/{id}/

Деактивация; жёсткое удаление — admin.

---

### GET /api/v1/suppliers/

Назначение: поставщики  
Право: аутентифицированный (изменение — storekeeper, admin)  

Query: `page`, `page_size`, `ordering`, `search` (name, phone, contact_person),
`is_active`, `include_inactive`

Ответ 200 — элемент:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| name | string | |
| phone | string | нормализованный |
| contact_person | string | |
| note | string | |
| is_active | bool | |
| created_at | datetime | |
| updated_at | datetime | |

---

### POST /api/v1/suppliers/

Запрос: `name` (да), `phone`, `contact_person`, `note`, `is_active`.  
Ответ 201.

### GET /api/v1/suppliers/{id}/

### PATCH /api/v1/suppliers/{id}/

### DELETE /api/v1/suppliers/{id}/

Деактивация; жёсткое удаление — admin.

---

### GET /api/v1/company-settings/

Назначение: единственная запись настроек организации  
Право: аутентифицированный (чтение); изменение — admin  

Ответ 200:
| Поле | Тип | Описание |
| --- | --- | --- |
| id | int | |
| name | string | наименование |
| phone | string | |
| address | string | |
| storage_terms | string | условия хранения |
| default_warranty_days | int | гарантия по умолчанию |
| loaner_obligations_text | string | текст обязательств подмены |
| created_at | datetime | |
| updated_at | datetime | |

Создание через API не предусмотрено (data-миграция + `get_company_settings`).

---

### PATCH /api/v1/company-settings/

Назначение: обновить реквизиты  
Право: admin  

Запрос: любой набор полей ответа (кроме id/timestamps).  
Ответ 200.  
Телефон нормализуется на сервере.

Альтернативный путь (если удобнее для ViewSet): `PATCH /api/v1/company-settings/{id}/`
с `id` единственной записи — допустим, но предпочтителен singleton без id в URL.

---

## Склады сервиса (read-only для обычных ролей)

Отдельный список не обязателен в этом слое; при необходимости:

### GET /api/v1/warehouses/

Query: `kind`, `client`, `is_active`, `search`  
Склады `kind != client` — только чтение для всех; правка имени/адреса — admin.
Создание складов сервиса через API запрещено (уже созданы миграцией).

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | warehouse_client_forbidden | | попытка привязать client к складу сервиса |

---

## Что считает / нормализует сервер

Фронтенд обязан брать из ответа, а не пересчитывать локально:

- `phone` — нормализованный вид `+7XXXXXXXXXX`
- `sale_price`, `price`, `min_stock` — строки decimal с сервера
- `is_active` после DELETE (деактивации)

Не отправляется / не хранится: остаток по номенклатуре (слой 04, агрегация движений).

---

## Коды ошибок слоя (сводка)

| code | HTTP | Где |
| --- | --- | --- |
| organization_inn_required | 400 | клиент-организация |
| warehouse_client_required | 400 | склад kind=client |
| warehouse_client_forbidden | 400 | client у склада сервиса |
| device_site_mismatch | 400 | site другого клиента |
| article_taken | 400 | Part.article |
| negative_price | 400 | Part / WorkType |
| negative_min_stock | 400 | Part |
| category_parent_self | 400 | PartCategory |
| validation_error | 400 | форма DRF |
