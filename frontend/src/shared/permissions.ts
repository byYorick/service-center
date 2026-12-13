export const ROLE_LABELS: Record<string, string> = {
  admin: "Администратор",
  receptionist: "Приёмщик",
  technician: "Мастер",
  storekeeper: "Кладовщик",
};

export const ROLE_OPTIONS = [
  { value: "admin", label: "Администратор" },
  { value: "receptionist", label: "Приёмщик" },
  { value: "technician", label: "Мастер" },
  { value: "storekeeper", label: "Кладовщик" },
] as const;

/** Код права на просмотр списка сотрудников (меню и RoleGate). */
export const PERM_VIEW_USERS = "accounts.view_user";

/** Справочники — Django-коды модели; чтение у всех аутентифицированных (контракт 03). */
export const PERM_VIEW_CLIENT = "clients.view_client";
export const PERM_ADD_CLIENT = "clients.add_client";
export const PERM_CHANGE_CLIENT = "clients.change_client";
export const PERM_DELETE_CLIENT = "clients.delete_client";

export const PERM_ADD_WAREHOUSE = "clients.add_warehouse";
export const PERM_CHANGE_WAREHOUSE = "clients.change_warehouse";
export const PERM_DELETE_WAREHOUSE = "clients.delete_warehouse";

export const PERM_ADD_DEVICE = "clients.add_device";
export const PERM_VIEW_DEVICE = "clients.view_device";
export const PERM_CHANGE_DEVICE = "clients.change_device";
export const PERM_DELETE_DEVICE = "clients.delete_device";

export const PERM_VIEW_PART = "warehouse.view_part";
export const PERM_ADD_PART = "warehouse.add_part";
export const PERM_CHANGE_PART = "warehouse.change_part";
export const PERM_DELETE_PART = "warehouse.delete_part";

export const PERM_ADD_PART_CATEGORY = "warehouse.add_partcategory";
export const PERM_CHANGE_PART_CATEGORY = "warehouse.change_partcategory";
export const PERM_DELETE_PART_CATEGORY = "warehouse.delete_partcategory";

export const PERM_VIEW_WORK_TYPE = "orders.view_worktype";
export const PERM_ADD_WORK_TYPE = "orders.add_worktype";
export const PERM_CHANGE_WORK_TYPE = "orders.change_worktype";
export const PERM_DELETE_WORK_TYPE = "orders.delete_worktype";

export const PERM_VIEW_SUPPLIER = "trade.view_supplier";
export const PERM_ADD_SUPPLIER = "trade.add_supplier";
export const PERM_CHANGE_SUPPLIER = "trade.change_supplier";
export const PERM_DELETE_SUPPLIER = "trade.delete_supplier";

export const PERM_VIEW_COMPANY_SETTINGS = "common.view_companysettings";
export const PERM_CHANGE_COMPANY_SETTINGS = "common.change_companysettings";

/** Себестоимость и стоимость запаса (BR-39). */
export const PERM_VIEW_COST = "warehouse.view_cost";

/** Операции склада: перемещение, списание, инвентаризация (storekeeper/admin). */
export const PERM_ADD_INVENTORY = "warehouse.add_inventory";
export const PERM_CHANGE_INVENTORY = "warehouse.change_inventory";
export const PERM_VIEW_INVENTORY = "warehouse.view_inventory";

/** Закупки (контракт 05). */
export const PERM_VIEW_PURCHASE = "trade.view_purchase";
export const PERM_ADD_PURCHASE = "trade.add_purchase";
export const PERM_CHANGE_PURCHASE = "trade.change_purchase";
export const PERM_DELETE_PURCHASE = "trade.delete_purchase";
/** Отмена проведённых документов (admin); также reverse кассы (контракт 08). */
export const PERM_VOID_DOCUMENT = "trade.void_document";

/** Заказы: просмотр / приём / правка (контракт 06). */
export const PERM_VIEW_REPAIR_ORDER = "orders.view_repairorder";
export const PERM_ADD_REPAIR_ORDER = "orders.add_repairorder";
export const PERM_ADD_ORDER_PART = "orders.add_orderpart";
/** Заказы: приём оплаты / возврат (контракт 08). */
export const PERM_CHANGE_REPAIR_ORDER = "orders.change_repairorder";
/** Выдача с долгом — admin (BR-17). */
export const PERM_CLOSE_ORDER_WITH_DEBT = "orders.close_order_with_debt";

/** Приём оборудования — admin, receptionist. */
export function canCreateOrder(role: string | null | undefined, permissions?: string[]): boolean {
  if (role === "admin" || role === "receptionist") {
    return true;
  }
  return hasPermission(permissions, PERM_ADD_REPAIR_ORDER);
}

/**
 * Оплата и возврат по заказу — только admin/receptionist.
 * У мастера есть change_repairorder, но CanPayOrder на сервере режет по роли.
 */
export function canPayOrder(role: string | null | undefined, permissions?: string[]): boolean {
  if (role !== "admin" && role !== "receptionist") {
    return false;
  }
  return hasPermission(permissions, PERM_CHANGE_REPAIR_ORDER);
}

/** Рабочий контур ремонта: список/доска заказов. */
export function canWorkOrders(role: string | null | undefined, permissions?: string[]): boolean {
  if (
    role === "admin" ||
    role === "receptionist" ||
    role === "technician" ||
    role === "storekeeper"
  ) {
    return true;
  }
  return hasPermission(permissions, PERM_VIEW_REPAIR_ORDER);
}

/** Очередь выдачи — admin, receptionist. */
export function canIssueOrders(role: string | null | undefined, permissions?: string[]): boolean {
  return canCreateOrder(role, permissions);
}

/** Продажи (контракт 09). */
export const PERM_VIEW_SALE = "trade.view_sale";
export const PERM_ADD_SALE = "trade.add_sale";
export const PERM_CHANGE_SALE = "trade.change_sale";
export const PERM_DELETE_SALE = "trade.delete_sale";
export const PERM_ADD_SALE_RETURN = "trade.add_salereturn";

/** Приход давальческих (ClientReceipt). */
export const PERM_ADD_CLIENT_RECEIPT = "warehouse.add_clientreceipt";
export const PERM_VIEW_CLIENT_RECEIPT = "warehouse.view_clientreceipt";

/** Подменный фонд (контракт 10; точные codename — после data-миграции API). */
export const PERM_VIEW_LOANER_ITEM = "loaners.view_loaneritem";
export const PERM_ADD_LOANER_ITEM = "loaners.add_loaneritem";
export const PERM_CHANGE_LOANER_ITEM = "loaners.change_loaneritem";

export function hasPermission(permissions: string[] | undefined, code: string): boolean {
  return Boolean(permissions?.includes(code));
}

/** Список / карточка фонда — storekeeper, receptionist, admin. */
export function canViewLoanerFund(
  role: string | null | undefined,
  permissions?: string[],
): boolean {
  if (role === "admin" || role === "storekeeper" || role === "receptionist") {
    return true;
  }
  return hasPermission(permissions, PERM_VIEW_LOANER_ITEM);
}

/** Постановка / ремонт / списание единицы — storekeeper, admin. */
export function canManageLoanerFund(
  role: string | null | undefined,
  permissions?: string[],
): boolean {
  if (role === "admin" || role === "storekeeper") {
    return true;
  }
  return (
    hasPermission(permissions, PERM_ADD_LOANER_ITEM) ||
    hasPermission(permissions, PERM_CHANGE_LOANER_ITEM)
  );
}

/** Выдача / разрешение подмены по заказу — receptionist, admin. */
export function canIssueLoaner(role: string | null | undefined, permissions?: string[]): boolean {
  if (role === "admin" || role === "receptionist") {
    return true;
  }
  return hasPermission(permissions, PERM_CHANGE_REPAIR_ORDER);
}

/** Кладовщик и админ управляют остатками (контракт 04). */
export function canOperateWarehouse(
  role: string | null | undefined,
  permissions?: string[],
): boolean {
  if (role === "admin" || role === "storekeeper") {
    return true;
  }
  return (
    hasPermission(permissions, PERM_ADD_INVENTORY) ||
    hasPermission(permissions, PERM_CHANGE_INVENTORY)
  );
}

/** Приход / возврат давальческих — кладовщик и админ (контракт 07). */
export function canManageClientStock(
  role: string | null | undefined,
  permissions?: string[],
): boolean {
  if (role === "admin" || role === "storekeeper") {
    return true;
  }
  return (
    hasPermission(permissions, PERM_ADD_CLIENT_RECEIPT) ||
    hasPermission(permissions, PERM_ADD_INVENTORY)
  );
}

/** Забор в ремонт — ещё и приёмщик (контракт 07). */
export function canTakeForRepair(role: string | null | undefined): boolean {
  return role === "admin" || role === "storekeeper" || role === "receptionist";
}
