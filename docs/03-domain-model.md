# Модель данных

Поля перечислены по существу: имя, тип, смысл. Технические поля `id`, `created_at`, `updated_at`,
`created_by` есть у всех документов и отдельно не упоминаются.

## Связи

```mermaid
erDiagram
    Client ||--o{ Device : "владеет"
    Client ||--o{ Warehouse : "свои склады"
    Client ||--o{ RepairOrder : "обращения"
    Device ||--o{ RepairOrder : "ремонты"
    Warehouse ||--o{ StockMovement : "движения по складу"
    Client ||--o{ StockMovement : "владелец давальческих"
    Part ||--o{ StockLot : "партии"
    StockLot ||--o{ StockMovement : "движения партии"
    StockLot ||--o{ OrderPart : "установлено в ремонт"
    StockLot ||--o{ SaleItem : "продано"
    Purchase ||--o{ PurchaseItem : "позиции"
    PurchaseItem ||--|| StockLot : "создаёт партию"
    Teardown ||--o{ TeardownItem : "снятые детали"
    TeardownItem ||--|| StockLot : "создаёт партию"
    Supplier ||--o{ Purchase : "поставки"
    Sale ||--o{ SaleItem : "позиции"
    RepairOrder ||--o{ StatusChange : "история статусов"
    RepairOrder ||--o{ OrderWork : "работы"
    RepairOrder ||--o{ OrderPart : "запчасти"
    RepairOrder ||--o{ Payment : "оплаты"
    RepairOrder |o--o| RepairOrder : "warranty_of"
    Sale ||--o{ Payment : "оплаты"
    Sale ||--o{ SaleReturn : "возвраты"
    RepairOrder ||--o{ LoanerIssue : "выданные подмены"
    WorkType ||--o{ OrderWork : "прайс работ"
    LoanerItem ||--o{ LoanerIssue : "история выдач"
    LoanerItem ||--o{ LoanerRepair : "ремонты фонда"
    LoanerRepair ||--o{ LoanerRepairPart : "запчасти"
    LoanerRepair ||--o{ LoanerRepairWork : "работы"
    Payment ||--|| CashTransaction : "проводка"
    LoanerIssue ||--o{ CashTransaction : "залог"
    User ||--o{ RepairOrder : "мастер и приёмщик"
```

## accounts

### User

Расширяет `AbstractUser`. Поля: `full_name`, `phone`, `is_active`.
Роль определяется членством в группе: `admin`, `receptionist`, `technician`, `storekeeper`.
Группы создаются data-миграцией вместе с правами.

## clients

### Client

- `kind` — частное лицо или организация
- `name` — ФИО или наименование
- `phone`, `social`, `email`
- `inn`, `legal_address` — заполняются для организации
- `note` — свободный комментарий
- `skip_approval` — ремонт без согласия клиента по смете
- `is_active`

### Warehouse

Единая модель для складов сервиса и клиентов.

- `kind` — `service_main`, `loaner_fund`, `exchange_fund`, `consignment_zone`, `client`
- `client` — заполнен только для `kind = client`, иначе пусто
- `name`, `code`, `address`
- `is_active`

Склады сервиса с видами `service_main`, `loaner_fund`, `exchange_fund`, `consignment_zone`
создаются data-миграцией как единственные экземпляры своего вида.

### Device

- `client` — владелец
- `site` — склад или объект клиента, где оборудование эксплуатируется, необязательно
- `kind`, `brand`, `model`, `serial_number`
- `note`

## equipment

- `EquipmentModel` хранит производителя, модель, тип и необязательные мощность и
  напряжение АКБ. `EquipmentRevision` хранит код, аппаратную и программную версии,
  источник. Ревизия принадлежит одной модели.
- `BoardRevision` принадлежит ревизии оборудования и хранит код PCB, версию,
  функциональный блок и источник. `FaultCode` принадлежит модели и при необходимости
  ревизии. Источник и его дата опциональны.
- `BoardImage` относится к ревизии платы и хранит размер, контрольную сумму и версию
  закрытого фото. `BoardComponent` относится к версии фото и хранит позицию, координаты
  X и Y от 0 до 1 и необязательные ссылки на запчасть и измерение той же ревизии платы.
- `Device` может ссылаться на модель и её ревизию. `RepairOrder` сохраняет модель и
  ревизию при приёмке, а также может хранить плату, код ошибки и место хранения
  конкретного устройства в данном ремонте. Исторические записи допускают пустые связи.

## diagnostics

- `DiagnosticEntry` — тип записи заказа. `DiagnosticRevision` хранит текст,
  технические реквизиты, автора, причину исправления и порядковый номер версии.
- `Measurement` привязано к отдельной версии и хранит `Decimal`, единицу и
  ожидаемое значение. `null` означает, что фактическое значение неизвестно.
- `RepairApproval` фиксирует смету и ответ клиента отдельными записями. Ответ
  ссылается на смету и сохраняет зафиксированную в ней сумму. Канал связи
  (`channel_kind`: телефон, соцсети, лично или без согласования) берётся из карточки клиента
  либо отмечается как личное согласование или работа без согласования и сохраняется
  снимком в `channel`. Если у клиента включено `skip_approval`, переход к ремонту
  не требует записанного согласия.
- `OrderAttachment` содержит метаданные приватного файла заказа, контрольную
  сумму, версию и необязательную связь с версией диагностики. Типы: `intake`,
  `diagnostic`, `repair`, `quality`, `document`. JPEG и PNG очищаются от метаданных.
  Видео WebM и MP4 хранятся без перекодирования, до 40 МиБ и 60 секунд на стороне клиента.
  Квота заказа — 100 файлов и 200 МиБ. У файла может быть источник кадра
  `webcam`, `microscope` или `thermal`. Материал испытаний может ссылаться на
  протокол текущего цикла и код пункта.

## quality и knowledge

- `TestTemplate` задаёт версию перечня обязательных и дополнительных испытаний.
  Пункт хранит `code`, `label`, `required` и необязательные признаки показа
  `needs_measurement`, `needs_mode`, `needs_load`, `needs_duration`.
  `TestProtocol` хранит снимок шаблона, результат, автора и технический отпечаток
  ремонта. `TestResult` хранит результат проверки и условия проведения.
- `RepairCase` хранит проверенное обезличенное описание выданного ремонта.
  Связь с исходным заказом используется для подтверждения источника и закрыта в API базы знаний.
  `RepairCaseRevision` хранит неизменяемые текст, теги и источник. У `RepairCase` есть указатель
  на текущую публикацию. `RepairCaseFile` хранит источник, применимость, метаданные и хеш
  приватной схемы или прошивки конкретной версии.

## warehouse

### PartCategory

- `name`, `parent` — дерево категорий

### Part

Каталожная позиция без количества.

- `category`
- `article` — артикул, уникальный
- `sku` — уникальный неизменяемый идентификатор из исходного артикула
- `name`, `unit`
- `sale_price` — базовая цена продажи новой детали
- `min_stock` — порог для подсветки в отчёте
- `target_stock` — необязательный целевой порог пополнения
- `manufacturer`, `mpn`, `package` — производитель, номер производителя и корпус
- `is_active`

### Технические данные компонента

- `Manufacturer` — справочник производителей с уникальным нормализованным именем.
- `PartMarking` — маркировка, уникальная внутри карточки по нормализованной записи.
- `PartParameterDefinition` — тип и единица или варианты значения, глобальная область
  или категория с подкатегориями. `PartParameterValue` связывает позицию с определением,
  хранит значение, источник, условия и уверенность.
- `Attachment` — версия файла с именем, UUID хранения, форматом, размером, SHA-256 и автором.
  Связь с номенклатурой задаёт права скачивания.

### Аналоги и комплекты

- `PartAlternative` связывает исходную запчасть с заменой и необязательной ревизией платы.
  Статус, условия и источник фиксирует администратор.
- `RepairKit` задаёт версию комплекта, `RepairKitItem` хранит уникальные позиции и количества.
  Применение комплекта создаёт потребности и не проводит складских документов.

### StockLot

Единица учёта склада. Количество и деньги считаются по партиям.

- `part`
- `condition` — `new`, `used`, `refurbished`
- `unit_cost` — себестоимость единицы, для давальческих и обменных равна нулю
- `sale_price` — индивидуальная цена продажи, необязательно; если пусто, берётся `part.sale_price`
- `source` — `purchase`, `opening`, `teardown`, `exchange`, `loaner`, `client`
- `source_ref` — ссылка на документ-основание в формате `kind:id` (AR-26)
- `barcode` — цифровой код с префиксом `2`, уникален в пределах модели (BR-48)
- `received_at`
- `note` — описание состояния для Б/У

Партия не хранит текущее количество и текущий склад: и то и другое вычисляется из движений.

### StorageLocation

Адрес склада. Поля `warehouse`, `parent`, `kind`, `code`, `name`, `barcode`.
Шкаф, полка и кассетница задают иерархию. Остатки существуют в ячейках и системных
зонах `UNPLACED` и `QUARANTINE`, с отдельным остатком по каждому владельцу.

### StockReservation

Резерв по партии, исходному адресу и владельцу. Ссылка `document_ref` указывает
на потребность заказа. Отдельно учитываются активный резерв, выдача, фактический
расход, возврат, брак и снятие резерва. Физический остаток остаётся суммой движений.
Зона ремонта хранится как адрес склада и учитывает только выданную туда часть.

### StockMovement

Единственный источник правды об остатках.

- `lot`
- `location` — адрес на складе движения; исторические записи получают `UNPLACED`
- `warehouse` — куда или откуда
- `owner` — клиент-владелец или пусто для собственности сервиса
- `quantity` — со знаком: приход положительный, расход отрицательный
- `kind` — `purchase_in`, `opening_in`, `transfer_out`, `transfer_in`, `order_out`, `order_return`,
  `sale_out`, `sale_return`, `teardown_in`, `teardown_out`, `write_off`, `inventory_adjust`,
  `client_in`, `client_out`
- `document_ref` — ссылка на документ-основание в формате `kind:id` (AR-26)
- `comment`

Перемещение между складами оформляется парой движений с одинаковым `document_ref`.

Остаток вычисляется как сумма `quantity` по срезу. Основные срезы: по партии,
по партии и складу, по номенклатуре и владельцу.

### Inventory, InventoryItem

Документ инвентаризации по складу: фактическое количество по партиям, расхождение,
и движения типа `inventory_adjust` при проведении.

- `Inventory`: `warehouse`, `status` — `draft | posted` (без `voided`, BR-45), `note`
- `InventoryItem`: `lot`, `counted_qty`, `system_qty` — снимок на момент строки,
  расхождение вычисляемое

### ClientReceipt, ClientReceiptItem

Документ прихода давальческих запчастей.

- `ClientReceipt`: `client`, `warehouse` — склад клиента (`kind = client`), `document_number`,
  `document_date`, `status` — `draft | posted` (без `voided`, BR-45), `note`
- `ClientReceiptItem`: `part`, `quantity`, `client_unit_price` — учётная цена клиента (не
  себестоимость сервиса), `lot` — созданная партия

При проведении создаются партии с `source = client`, `unit_cost = 0`, `owner = client` и
движения `client_in`. Учётная цена клиента хранится в позиции и отчётах, но не в `unit_cost`
партии.

## trade

### Supplier

- `name`, `phone`, `contact_person`, `note`, `is_active`

### Purchase, PurchaseItem

- `Purchase`: `supplier`, `date`, `document_number` — номер документа поставщика,
  `total` — вычисляется, `cash_transaction` — проводка расхода, `note`
- `PurchaseItem`: `part`, `condition`, `quantity`, `unit_cost`, `sale_price`,
  `reserved_for_order` — заказ-наряд, ожидающий эту запчасть, необязательно, `lot` — созданная партия,
  `request_item` — необязательная позиция заявки на закупку (D03)
- `PurchaseItemPlacement`: `purchase_item`, `location`, `quantity` — плановое размещение строки
  черновика. Сумма размещений не больше количества строки; остаток при проведении поступает
  на `UNPLACED`. Допустимы ячейка основного склада и `UNPLACED`.

### SupplierOffer, PurchaseRequest, PurchaseRequestItem

- `SupplierOffer` хранит номенклатуру, артикул поставщика, условия заказа, цену в валюте
  поставщика, наличие и срок актуальности сведений.
- `PurchaseRequest` хранит поставщика, ожидаемую дату поставки и состояние заявки.
- `PurchaseRequestItem` хранит количество, необязательную потребность ремонта и условия
  выбранного предложения. Полученное количество рассчитывается по проведённым закупкам.

### Sale, SaleItem

- `Sale`: `client` — необязательно для розницы без клиента, `date`, `number`,
  `discount`, `total`, `cost_total`, `margin` — вычисляемые,
  `status` — `draft | posted | voided` (BR-45)
- `SaleItem`: `lot`, `quantity`, `price`, `unit_cost` — фиксируется на момент продажи

### SaleReturn, SaleReturnItem

Возврат от покупателя по проведённой продаже.

- `SaleReturn`: `sale`, `date`, `status` — `draft | posted | voided`, `note`
- `SaleReturnItem`: исходная `SaleItem` / `lot`, `quantity`, `unit_cost` — та же
  себестоимость списания (BR-36)

При проведении — движения `sale_return` по исходным партиям.

### Teardown, TeardownItem

- `Teardown`: `source_lot` или `source_loaner_item` — что разбирается, `date`,
  `source_cost` — себестоимость донора, `note`
- `TeardownItem`: `part`, `quantity`, `estimated_value` — оценка, `allocated_cost` — рассчитанная
  доля себестоимости донора, `lot` — созданная партия

Себестоимость донора распределяется пропорционально `estimated_value`. Неликвид оформляется
позицией с нулевой оценкой и списывается движением `write_off`.

## orders

### RepairOrder

- `number` — `ГОД-ННННН`, сквозной в пределах года
- `client`, `device`
- `status`, `closure_type`
- `receptionist`, `technician`
- `accepted_at`, `promised_at`, `closed_at`
- `defect_declared` — неисправность со слов клиента
- `completeness`, `appearance` — комплектность и внешнее состояние при приёме
- `diagnosis` — заключение мастера
- `urgency`
- `estimate` — предварительная стоимость, озвученная клиенту
- `discount`
- `warranty_days` — срок гарантии в днях; при создании по умолчанию из
  `CompanySettings.default_warranty_days`
- `warranty_of` — FK на исходный заказ при гарантийном возврате; пусто у обычного приёма.
  Исходный заказ при открытии гарантии не меняет статус (остаётся `issued`)
- `barcode` — цифровой код с префиксом `1`, уникален в пределах модели (BR-48)

Вычисляемые свойства: `works_total`, `parts_total`, `loaner_total`, `total`, `paid`,
`deposit_applied`, `debt`, `cost_total`, `margin`.

### StatusChange

- `order`, `from_status`, `to_status`, `user`, `created_at`, `comment`

### OrderWork

- `order`, `work_type`, `quantity`, `price`, `performer`, `discount`

### RepairPartRequirement

Потребность заказа содержит номенклатуру, требуемое количество, комментарий и автора.
При отмене сохраняются дата и сотрудник. Складские резервы читаются по ссылке на
потребность. Историческая запись расхода сохраняется в `OrderPart`. У новой позиции
расхода может быть ссылка на резерв, из которого деталь была выдана.

### OrderPart

- `order`, `lot`, `quantity`, `price`, `unit_cost`, `is_consignment`

Для давальческой детали `price` равен нулю, `unit_cost` равен нулю, `is_consignment` истинно.

### WorkType

- `name`, `price`, `default_duration`, `category`, `is_active`

## loaners

### LoanerItem

- `part` — номенклатура, к которой относится единица
- `inventory_no` — инвентарный номер, уникальный
- `serial_number`
- `condition`
- `state` — `in_fund`, `at_client`, `sold`, `repairing`, `written_off`
- `exchange_price` — цена при обмене
- `acquired_cost`, `invested_cost` — стоимость поступления и накопленные вложения в восстановление
- `origin` — `purchase`, `exchange`, `own_stock`
- `origin_order` — заказ, по которому единица попала в фонд, необязательно
- `barcode` — цифровой код с префиксом `3`, уникален в пределах модели (BR-48)

### LoanerIssue

- `order`, `item`
- `issued_at`, `issued_by`, `due_date`
- `deposit_amount`
- `resolution` — `pending`, `returned`, `exchanged`, `lost`
- `resolved_at`, `resolved_by`
- `condition_on_return`, `comment`

### LoanerRepair, LoanerRepairPart, LoanerRepairWork

Учётный документ восстановления подменной единицы (BR-27, BR-46).

- `LoanerRepair`: `item`, `status` — `draft | posted | voided` (BR-45), `note`,
  `posted_at`, `voided_at`; вычисляемые `parts_cost`, `works_cost`, `cost_total`
- `LoanerRepairPart`: `lot`, `quantity`, `unit_cost` — снимок себестоимости при проведении
- `LoanerRepairWork`: `work_type`, `quantity`, `price` — стоимость вложения в восстановление
  (не цена для клиента)

Создание черновика переводит `item.state` в `repairing`. Проведение списывает партии
движениями `write_off` с `document_ref = loanerrepair:{id}`, прибавляет `cost_total` к
`invested_cost` и возвращает единицу в `in_fund`. Удаление черновика возвращает единицу
в `in_fund` без движений. Отмена проведённого: обратные движения, вычитание `cost_total`
из `invested_cost`, единица остаётся `in_fund` (эпизод ремонта аннулирован).
Единицу в `repairing` выдать нельзя (BR-21, BR-46).

## finance

### Payment

- `order` или `sale` — заполнено ровно одно
- `amount` — всегда положительный `Decimal`
- `method` — `cash`, `card`, `transfer`
- `kind` — `advance`, `final`, `deposit_applied`, `refund`
- `cash_transaction`
- `user`

`refund` — возврат денег клиенту: уменьшает `paid` документа (заказ или продажа),
не пишется отрицательной суммой (BR-31, BR-49).

### CashTransaction

- `direction` — приход или расход
- `kind` — `repair_revenue`, `sale_revenue`, `deposit_in`, `deposit_out`, `deposit_applied`,
  `purchase_expense`, `other_in`, `other_out`
- `amount`, `method`
- `document_ref` — формат `kind:id` (AR-26); для ручных прочих — `manual:{uuid}` или аналог
- `user`, `created_at`, `comment`

Залоговые операции учитываются отдельно от выручки: баланс кассы и выручка за смену
считаются разными выборками по `kind`.

## printing

### PrintJob

- `template` — вид этикетки
- `object_ref` — что печатали
- `payload_size`, `copies`
- `status` — `queued`, `printed`, `failed`
- `error`
- `user`, `created_at`

## Настройки организации

### CompanySettings

Одна запись: наименование, телефон, адрес, условия хранения оборудования,
`default_warranty_days` — срок гарантии по умолчанию для новых заказ-нарядов,
текст обязательств при выдаче подмены. Используется в печатных формах.
Часовой пояс организации сюда не входит — это `TIME_ZONE` из окружения (AR-20).
