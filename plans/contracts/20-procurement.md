# Контракт слоя 20. Снабжение

Префикс `/api/v1`. Для просмотра нужны `trade.view_purchase` и
`warehouse.view_cost`. Создание заявки и черновика прихода дополнительно требует
`trade.add_purchase`. Изменение предложений, подтверждение и отмена заявки требуют
`trade.change_purchase`. По умолчанию доступ есть у администратора и кладовщика.

| Метод и путь | Назначение |
| --- | --- |
| `GET/POST /supplier-offers/` | Список и создание предложений |
| `GET/PATCH /supplier-offers/{id}/` | Просмотр и изменение предложения |
| `GET /supplier-offers/compare/?part=&quantity=` | Расчёт количества, цены и наличия |
| `GET/POST /purchase-requests/` | Список и создание черновика заявки |
| `GET /purchase-requests/{id}/` | Позиции, зафиксированная цена и исполнение |
| `POST /purchase-requests/{id}/confirm/` | Подтверждение и фиксация покрытия |
| `POST /purchase-requests/{id}/cancel/` | Отмена с полем `reason` |
| `POST /purchase-requests/{id}/receipts/` | Создание черновика фактической закупки |
| `GET /procurement/deficit/` | Сводка дефицита на складе сервиса |
| `GET /procurement/needs/?part=` | Активные потребности выбранной номенклатуры |

Предложение содержит `supplier`, `part`, `vendor_sku`, `url`, `unit_price`, `currency`,
`pack_size`, `minimum_quantity`, `order_multiple`, `delivery_cost`, `available_quantity`,
`lead_days`, `observed_at`, `valid_until` и `source`. Цена и количество передаются
строками decimal. `null` для наличия или доставки означает неизвестное значение.
Сравнение возвращает `goods_total` и `total` с доставкой при известной стоимости,
`availability` (`enough`, `shortfall`, `unknown`), `fresh` и округлённое количество.

Для заявки передаются `supplier`, `expected_on`, `comment` и позиции `items` с `part`,
`quantity`, необязательными `requirement` и `offer`. Ответ содержит `draft`,
`confirmed` или `cancelled` в `status`, а также `fully_received` и `overdue`.
В позиции отдельно доступны `quantity`, `coverage`, `received` и `drafted`.

В фактическом приходе передаются `items` с идентификатором строки заявки `item`,
количеством `quantity` и фактической `unit_cost` в рублях. Для рублёвого предложения
зафиксированная цена используется по умолчанию. Приход создаёт обычный черновик
закупки, в позиции которого возвращаются `request_item` и `request_id`. Склад, касса
и резерв обновляются атомарно при существующем действии `POST /purchases/{id}/post/`.
Подтверждение и создание прихода поддерживают `Idempotency-Key`. Ошибки полей
возвращаются с `400`, конфликт допустимого состояния или количества с `409`.
