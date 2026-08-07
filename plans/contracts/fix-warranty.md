# Контракт: гарантийный возврат (fix §4)

Заменяет путь reopen через статус `warranty_return` на том же заказе
(устаревшее упоминание в `plans/contracts/06-orders.md` при transition).
Спецификация: BR-20, `docs/03-domain-model.md` (`warranty_of`).

Базовый префикс: `/api/v1/`. Деньги — `string(decimal)`.

Сервис (целевой): `apps.orders.services.orders.open_warranty_return`.

---

## Поведение

1. Исходный заказ в финальном статусе `issued` (иные финальные — по решению реализации,
   но не `accepted`/`in_repair` и т.п.).
2. Проверка срока: `timezone.now() <= order.closed_at + timedelta(days=order.warranty_days)`.
3. Создаётся **новый** `RepairOrder`:
   - `warranty_of =` исходный заказ;
   - `client`, `device` — с исходного;
   - `status = accepted`;
   - новый `number` и `barcode`;
   - `warranty_days` — из тела запроса или `CompanySettings.default_warranty_days`;
   - `receptionist` = текущий пользователь (если роль приёмщик/admin);
   - `closed_at` / `closure_type` пустые; `issued_with_debt` не копируется.
4. Исходный заказ **не меняется** (остаётся `issued`, `closed_at` сохраняется).
5. Пишется `StatusChange` только у **нового** заказа (`'' → accepted`).
6. Деньги и склад исходного не откатываются (BR-20).

Статус `warranty_return` в машине переходов **не используется** и из `OrderStatus` /
`TRANSITIONS` убирается при реализации.

---

## Эндпоинты

### POST /api/v1/orders/{id}/open-warranty-return/

Назначение: открыть гарантийный цикл — создать новый заказ-наряд  
Право: receptionist, admin

`{id}` — идентификатор **исходного** (выданного) заказа.

Запрос:
| Поле | Тип | Обязательно | Описание |
| --- | --- | --- | --- |
| defect_declared | string | да | неисправность по гарантии со слов клиента |
| completeness | string | нет | |
| appearance | string | нет | |
| urgency | string | нет | default `normal` |
| promised_at | datetime\|null | нет | |
| estimate | string(decimal)\|null | нет | |
| discount | string(decimal) | нет | default `"0.00"` |
| warranty_days | int | нет | иначе `CompanySettings.default_warranty_days` |
| diagnosis | string | нет | |
| technician | int\|null | нет | назначить сразу |
| comment | string | нет | в начальный StatusChange нового заказа |

Ответ 201: полная карточка **нового** заказа (как `GET /api/v1/orders/{new_id}/`), плюс:

| Поле | Тип | Описание |
| --- | --- | --- |
| warranty_of | int | id исходного заказа |
| warranty_of_number | string | номер исходного для UI |

Ошибки:
| HTTP | code | rule | Когда |
| --- | --- | --- | --- |
| 400 | order_not_issued | BR-20 | исходный не в статусе `issued` |
| 400 | warranty_expired | BR-20 | срок `closed_at + warranty_days` истёк |
| 400 | closed_at_required | BR-20 | у исходного нет `closed_at` |
| 400 | defect_required | | пустая неисправность |
| 400 | negative_amount | | estimate/discount < 0 |
| 404 | | BR-40 | заказ не найден / недоступен |

---

## Поля карточки заказа (дополнение)

В `GET /api/v1/orders/{id}/` и списках (по необходимости):

| Поле | Тип | Описание |
| --- | --- | --- |
| warranty_of | int\|null | FK на исходный; null у обычного приёма |
| warranty_of_number | string\|null | |
| warranty_children_count | int | опционально: число гарантийных заказов от этого |

При создании обычного заказа (`POST /api/v1/orders/`) default `warranty_days` —
из `CompanySettings.default_warranty_days`, не хардкод `30`.

---

## Что не делает этот эндпоинт

- Не меняет статус исходного заказа.
- Не создаёт `Payment` / возврат денег автоматически.
- Не откатывает `OrderPart` / движения склада исходного.
- Не принимает оплату — оплаты только по новому заказу обычными эндпоинтами слоя 08.
