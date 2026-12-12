import type {
  CashDirection,
  CashKind,
  ClientKind,
  ClientReceiptStatus,
  DepositAction,
  InventoryStatus,
  LabelTemplate,
  LoanerItemState,
  LoanerOrigin,
  LoanerResolution,
  LotCondition,
  LotSource,
  MovementKind,
  OrderStatus,
  OrderUrgency,
  PaymentKind,
  PaymentMethod,
  PrintJobStatus,
  PurchaseStatus,
  SaleStatus,
  WarehouseKind,
} from "@/api/types";

export const CLIENT_KIND_LABELS: Record<ClientKind, string> = {
  person: "Частное лицо",
  organization: "Организация",
};

export const CLIENT_KIND_OPTIONS = [
  { value: "person" as const, label: "Частное лицо" },
  { value: "organization" as const, label: "Организация" },
];

export const WAREHOUSE_KIND_LABELS: Record<WarehouseKind, string> = {
  service_main: "Основной склад сервиса",
  loaner_fund: "Подменный фонд",
  exchange_fund: "Обменный фонд",
  consignment_zone: "Зона давальческих",
  client: "Склад клиента",
};

export const LOT_CONDITION_LABELS: Record<LotCondition, string> = {
  new: "Новая",
  used: "Б/У",
  refurbished: "Восстановленная",
};

export const LOT_CONDITION_OPTIONS = [
  { value: "new" as const, label: "Новая" },
  { value: "used" as const, label: "Б/У" },
  { value: "refurbished" as const, label: "Восстановленная" },
];

export const LOT_SOURCE_LABELS: Record<LotSource, string> = {
  purchase: "Закупка",
  teardown: "Разборка",
  exchange: "Обмен",
  loaner: "Подменный фонд",
  client: "Клиент",
  opening: "Начальный остаток",
};

export const MOVEMENT_KIND_LABELS: Record<MovementKind, string> = {
  purchase_in: "Приход от поставщика",
  opening_in: "Ввод начального остатка",
  transfer_out: "Перемещение: расход",
  transfer_in: "Перемещение: приход",
  order_out: "Списание в заказ",
  order_return: "Возврат из заказа",
  sale_out: "Продажа",
  sale_return: "Возврат от покупателя",
  teardown_in: "Приход с разборки",
  teardown_out: "Списание донора",
  write_off: "Списание",
  inventory_adjust: "Корректировка инвентаризации",
  client_in: "Приход давальческой",
  client_out: "Расход давальческой",
};

export const INVENTORY_STATUS_LABELS: Record<InventoryStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
};

export const INVENTORY_STATUS_OPTIONS = [
  { value: "draft" as const, label: "Черновик" },
  { value: "posted" as const, label: "Проведена" },
];

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
  accepted: "Принят",
  diagnostics: "Диагностика",
  approval: "Согласование",
  awaiting_parts: "Ожидание запчастей",
  in_repair: "В ремонте",
  quality_check: "Контроль качества",
  ready: "Готов к выдаче",
  issued: "Выдан",
  declined: "Отказ клиента",
  irreparable: "Неремонтопригоден",
};

/** Подписи кнопок перехода (CTA), а не названия статусов. */
export const ORDER_TRANSITION_ACTION_LABELS: Partial<Record<OrderStatus, string>> = {
  diagnostics: "Диагностика",
  approval: "Согласование",
  awaiting_parts: "Ожидание запчастей",
  in_repair: "Ремонт",
  quality_check: "На контроль качества",
  ready: "Готов к выдаче",
  issued: "Выдать",
  declined: "Отказ клиента",
  irreparable: "Неремонтопригоден",
};

export const ORDER_STATUS_OPTIONS = (
  Object.entries(ORDER_STATUS_LABELS) as [OrderStatus, string][]
).map(([value, label]) => ({ value, label }));

export const ORDER_URGENCY_LABELS: Record<OrderUrgency, string> = {
  normal: "Обычная",
  urgent: "Срочная",
};

export const ORDER_URGENCY_OPTIONS = [
  { value: "normal" as const, label: "Обычная" },
  { value: "urgent" as const, label: "Срочная" },
];

export const PURCHASE_STATUS_LABELS: Record<PurchaseStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
  voided: "Отменена",
};

export const PURCHASE_STATUS_OPTIONS = [
  { value: "draft" as const, label: "Черновик" },
  { value: "posted" as const, label: "Проведена" },
  { value: "voided" as const, label: "Отменена" },
];

export const SALE_STATUS_LABELS: Record<SaleStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
  voided: "Отменена",
};

export const SALE_STATUS_OPTIONS = [
  { value: "draft" as const, label: "Черновик" },
  { value: "posted" as const, label: "Проведена" },
  { value: "voided" as const, label: "Отменена" },
];

export const CLIENT_RECEIPT_STATUS_LABELS: Record<ClientReceiptStatus, string> = {
  draft: "Черновик",
  posted: "Проведён",
};

export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = {
  cash: "Наличные",
  card: "Карта",
  transfer: "Перевод",
};

export const PAYMENT_METHOD_OPTIONS = (
  Object.entries(PAYMENT_METHOD_LABELS) as [PaymentMethod, string][]
).map(([value, label]) => ({ value, label }));

export const PAYMENT_KIND_LABELS: Record<PaymentKind, string> = {
  advance: "Аванс",
  final: "Доплата",
  deposit_applied: "Зачёт залога",
  refund: "Возврат",
};

export const PAYMENT_KIND_OPTIONS = [
  { value: "advance" as const, label: "Аванс" },
  { value: "final" as const, label: "Доплата" },
];

export const CASH_DIRECTION_LABELS: Record<CashDirection, string> = {
  in: "Приход",
  out: "Расход",
};

export const CASH_DIRECTION_OPTIONS = [
  { value: "in" as const, label: "Приход" },
  { value: "out" as const, label: "Расход" },
];

export const CASH_KIND_LABELS: Record<CashKind, string> = {
  repair_revenue: "Выручка ремонта",
  sale_revenue: "Выручка продажи",
  deposit_in: "Приём залога",
  deposit_out: "Возврат залога",
  deposit_applied: "Зачёт залога",
  purchase_expense: "Расход на закупку",
  other_in: "Прочий приход",
  other_out: "Прочий расход",
};

export const CASH_KIND_OPTIONS = (Object.entries(CASH_KIND_LABELS) as [CashKind, string][]).map(
  ([value, label]) => ({ value, label }),
);

export const LOANER_ITEM_STATE_LABELS: Record<LoanerItemState, string> = {
  in_fund: "В фонде",
  at_client: "У клиента",
  sold: "Продана / обменена",
  repairing: "На восстановлении",
  written_off: "Списана",
};

export const LOANER_ITEM_STATE_OPTIONS = (
  Object.entries(LOANER_ITEM_STATE_LABELS) as [LoanerItemState, string][]
).map(([value, label]) => ({ value, label }));

export const LOANER_ORIGIN_LABELS: Record<LoanerOrigin, string> = {
  purchase: "Закупка",
  exchange: "Обменный фонд",
  own_stock: "Собственные остатки",
};

export const LOANER_ORIGIN_OPTIONS = (
  Object.entries(LOANER_ORIGIN_LABELS) as [LoanerOrigin, string][]
).map(([value, label]) => ({ value, label }));

export const LOANER_RESOLUTION_LABELS: Record<LoanerResolution, string> = {
  pending: "Открыта",
  returned: "Возврат",
  exchanged: "Обмен",
  lost: "Утрата",
};

export const DEPOSIT_ACTION_LABELS: Record<DepositAction, string> = {
  refund: "Вернуть клиенту",
  apply: "Зачесть в оплату заказа",
};

export const DEPOSIT_ACTION_OPTIONS = (
  Object.entries(DEPOSIT_ACTION_LABELS) as [DepositAction, string][]
).map(([value, label]) => ({ value, label }));

export const LABEL_TEMPLATE_LABELS: Record<LabelTemplate, string> = {
  order: "Заказ-наряд",
  lot: "Партия",
  loaner_item: "Подменная единица",
  warehouse: "Склад",
  location: "Место хранения",
};

export const LABEL_TEMPLATE_OPTIONS = (
  Object.entries(LABEL_TEMPLATE_LABELS) as [LabelTemplate, string][]
).map(([value, label]) => ({ value, label }));

export const PRINT_JOB_STATUS_LABELS: Record<PrintJobStatus, string> = {
  queued: "В очереди",
  printed: "Напечатано",
  failed: "Ошибка",
};

export const PRINT_JOB_STATUS_OPTIONS = (
  Object.entries(PRINT_JOB_STATUS_LABELS) as [PrintJobStatus, string][]
).map(([value, label]) => ({ value, label }));

/** В URL: `service` → собственность сервиса (owner пустой в API). */
export const OWNER_SERVICE_FILTER = "service";

export function activeLabel(isActive: boolean): string {
  return isActive ? "Активен" : "Неактивен";
}
