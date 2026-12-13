# Контракт слоя 21. Оборудование

Префикс `/api/v1`. Каталог читается с `clients.view_device`. Создание и исправление
записей требуют также `clients.change_device`. Модель и ревизия родительских связей
зарегистрированной записи сохраняются. Удаление записей каталога через API отсутствует.

| Путь | Поля записи |
| --- | --- |
| `/equipment-models/` | `manufacturer`, `name`, `kind`, `rated_power_w`, `battery_voltage_v` |
| `/equipment-revisions/` | `equipment_model`, `code`, `hardware_revision`, `firmware_revision`, `source` |
| `/board-revisions/` | `equipment_revision`, `pcb_code`, `version`, `functional_block`, `source` |
| `/fault-codes/` | `equipment_model`, `equipment_revision`, `code`, `description`, `source`, `source_date` |

Коллекции принимают `GET/POST`, отдельная запись `GET/PATCH`. Списки поддерживают
`search` и стандартную пагинацию. Ревизии фильтруются по `equipment_model`, платы
по `equipment_revision`, коды по обоим полям. Для кодов `applies_to` возвращает общие
коды модели и коды указанной ревизии. `applies_to=0` возвращает общие коды.
Неизвестные мощность и напряжение передаются как `null`, заданные значения — строки decimal.

`Device` принимает необязательные `equipment_model` и `equipment_revision` при
создании и изменении. Приёмка `POST /orders/` принимает `device_location` в одиночном
запросе и в каждой строке `items`. `GET /orders/device-locations/` с правом
`orders.view_repairorder` выдаёт разрешённые адреса с поиском по коду и названию.

`PATCH /orders/{id}/equipment/` принимает `equipment_model`, `equipment_revision`,
`board_revision`, `fault_code`, `device_location`. Поля допускают `null`. Изменение
родительской модели или ревизии очищает зависимые связи, если запрос их не заменяет.
Ответ — карточка заказа. Право `orders.change_repairorder` применяется вместе с BR-20
и BR-40. Некорректная комбинация возвращает `400 equipment_mismatch`, дубликат
записи каталога — `409 equipment_duplicate`.

`GET /orders/` и доска поддерживают `device`, `equipment_model`, `equipment_revision`,
`board_revision` и `fault_code`. Текстовый поиск включает серийный номер, модель,
код ревизии, обозначение платы и код ошибки. Фильтры не расширяют область BR-40.
