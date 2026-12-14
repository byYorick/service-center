/**
 * Тонкие алиасы поверх OpenAPI-схемы (CS-23).
 * Поля не дублируются вручную — только `components["schemas"][...]`.
 */
import type { components, operations } from "./generated/schema";

export type AccessToken = components["schemas"]["AccessToken"];
export type LoginPayload = components["schemas"]["Login"];
export type Me = components["schemas"]["Me"];
export type User = components["schemas"]["User"];
export type UserCreate = components["schemas"]["UserCreate"];
export type UserUpdate = components["schemas"]["PatchedUserUpdate"];
export type PaginatedUserList = components["schemas"]["PaginatedUserList"];
export type Role = components["schemas"]["RoleEnum"];

const ROLE_VALUES: readonly Role[] = ["admin", "receptionist", "technician", "storekeeper"];

/** Сужает `me.role` / `user.role` из схемы до RoleEnum. */
export function asRole(value: Me["role"] | User["role"]): Role | null {
  if (typeof value !== "string") {
    return null;
  }
  return (ROLE_VALUES as readonly string[]).includes(value) ? (value as Role) : null;
}

/* ——— Справочники (слой 03) ——— */

export type ClientKind = components["schemas"]["ClientKindEnum"];
export type WarehouseKind = components["schemas"]["WarehouseKindEnum"];

export type Client = components["schemas"]["Client"];
export type ClientWrite = components["schemas"]["ClientWrite"];
export type ClientUpdate = components["schemas"]["PatchedClientUpdate"];
export type ClientBrief = components["schemas"]["ClientBrief"];
export type PaginatedClientList = components["schemas"]["PaginatedClientList"];

export type Warehouse = components["schemas"]["Warehouse"];
export type ClientWarehouseWrite = components["schemas"]["ClientWarehouseWrite"];
export type ClientWarehouseUpdate = components["schemas"]["PatchedClientWarehouseUpdate"];
export type PaginatedWarehouseList = components["schemas"]["PaginatedWarehouseList"];

export type Device = components["schemas"]["Device"];
export type DeviceWrite = components["schemas"]["DeviceWrite"];
export type DeviceUpdate = components["schemas"]["PatchedDeviceUpdate"];
export type PaginatedDeviceList = components["schemas"]["PaginatedDeviceList"];

export type PartCategory = components["schemas"]["PartCategory"];
export type PartCategoryWrite = components["schemas"]["PartCategoryWrite"];
export type PartCategoryUpdate = components["schemas"]["PatchedPartCategoryUpdate"];
export type PaginatedPartCategoryList = components["schemas"]["PaginatedPartCategoryList"];

export type Part = components["schemas"]["Part"];
export type PartWrite = components["schemas"]["PartWrite"];
export type PartUpdate = components["schemas"]["PatchedPartUpdate"];
export type PaginatedPartList = components["schemas"]["PaginatedPartList"];

export type WorkType = components["schemas"]["WorkType"];
export type WorkTypeWrite = components["schemas"]["WorkTypeWrite"];
export type WorkTypeUpdate = components["schemas"]["PatchedWorkTypeUpdate"];
export type PaginatedWorkTypeList = components["schemas"]["PaginatedWorkTypeList"];

export type Supplier = components["schemas"]["Supplier"];
export type SupplierWrite = components["schemas"]["SupplierWrite"];
export type SupplierUpdate = components["schemas"]["PatchedSupplierUpdate"];
export type PaginatedSupplierList = components["schemas"]["PaginatedSupplierList"];

export type CompanySettings = components["schemas"]["CompanySettings"];
export type CompanySettingsUpdate = components["schemas"]["PatchedCompanySettingsUpdate"];

/* ——— Склад (слой 04) ——— */

export type LotCondition = components["schemas"]["LotConditionEnum"];
export type LotSource = components["schemas"]["SourceEnum"];
export type MovementKind = StockMovement["kind"];
export type InventoryStatus = components["schemas"]["InventoryStatusEnum"];

export type LotPlacement = components["schemas"]["LotPlacement"];
/** Строка списка партий (`GET /lots/`). */
export type StockLot = components["schemas"]["LotList"];
/** Карточка партии с движениями (`GET /lots/{id}/`). */
export type StockLotDetail = components["schemas"]["Lot"];
/** Партии номенклатуры (`GET /parts/{id}/lots/`). */
export type PartLot = components["schemas"]["PartLot"];
export type PaginatedLotList = components["schemas"]["PaginatedLotListList"];
export type PaginatedPartLotList = components["schemas"]["PaginatedPartLotList"];

export type StockMovement = components["schemas"]["StockMovement"];
export type StockRow = components["schemas"]["StockRow"];
export type StockListResponse = components["schemas"]["PaginatedStockRowList"];

export type PickPreview = components["schemas"]["PickPreview"];
export type PickPreviewAllocation = components["schemas"]["PickPreviewAllocation"];

export type StockTransferWrite = components["schemas"]["StockTransfer"];
export type StockTransferResult = components["schemas"]["StockTransferResponse"];
export type StockWriteOffWrite = components["schemas"]["StockWriteOff"];

/**
 * Ввод уже имеющихся остатков (без закупки/кассы).
 * TODO(api-types): заменить на components["schemas"] после make api-types.
 */
export type StockOpeningWrite = {
  location?: components["schemas"]["StockOpening"]["location"];
  part: number;
  warehouse: number;
  quantity: string;
  unit_cost?: string;
  condition?: LotCondition;
  sale_price?: string | null;
  note?: string;
  comment?: string;
};

export type StockOpeningResult = {
  document_ref: string;
  lot_id: number;
  lot_barcode: string;
  movement: StockMovement;
};

export type Inventory = components["schemas"]["InventoryList"];
export type InventoryDetail = components["schemas"]["Inventory"];
export type InventoryWrite = components["schemas"]["InventoryCreate"];
export type InventoryItem = components["schemas"]["InventoryItem"];
export type InventoryLineWrite = components["schemas"]["InventoryLineWrite"];
export type InventoryApplyResult = components["schemas"]["InventoryApplyResponse"];
export type PaginatedInventoryList = components["schemas"]["PaginatedInventoryListList"];
export type PaginatedInventoryItemList = components["schemas"]["PaginatedInventoryItemList"];

/* ——— Заказ-наряды (слой 06) ——— */

export type OrderStatus = components["schemas"]["RepairOrderDetail"]["status"];
export type ClosureType = components["schemas"]["ClosureTypeEnum"];
export type OrderUrgency = components["schemas"]["UrgencyEnum"];

export type OrderListItem = components["schemas"]["RepairOrderList"];
export type RepairOrder = components["schemas"]["RepairOrderDetail"];
export type OrderWork = components["schemas"]["OrderWork"];
export type OrderPart = components["schemas"]["OrderPart"];
export type OrderCreateWrite = Omit<
  components["schemas"]["RepairOrderCreate"],
  "defect_declared"
> & {
  defect_declared?: string;
};
export type OrderBulkCreateItemWrite = {
  device: number;
  device_location?: number | null;
  defect_declared?: string;
  completeness?: string;
  appearance?: string;
};
export type OrderBulkCreateWrite = {
  client: number;
  items: OrderBulkCreateItemWrite[];
  urgency?: OrderUrgency;
  promised_at?: string | null;
  estimate?: string | null;
  discount?: string;
  warranty_days?: number;
  diagnosis?: string;
  technician?: number | null;
};
export type OrderBulkCreateResult = {
  items: RepairOrder[];
};
export type OrderUpdateWrite = components["schemas"]["PatchedRepairOrderUpdate"];
export type OrderTransitionWrite = components["schemas"]["Transition"];
export type OrderTransitionResult = components["schemas"]["TransitionResponse"];
export type OrderStatusChange = components["schemas"]["StatusChange"];
export type OrderWorkWrite = components["schemas"]["OrderWorkWrite"];
export type OrderPartWrite = components["schemas"]["OrderPartWrite"];

/** Пакетный ответ POST .../works|parts/ с items[]. */
export type OrderLinesMoney = {
  works_total: string;
  parts_total: string;
  total: string;
  paid: string;
  debt: string;
};

export type OrderWorksBulkResult = {
  items: OrderWork[];
  order: OrderLinesMoney;
};

export type OrderPartsBulkResult = {
  items: OrderPart[];
  order: OrderLinesMoney;
};

export type BulkTransitionWrite = Omit<
  components["schemas"]["BulkTransition"],
  "comment" | "issued_with_debt"
> & {
  comment?: string;
  issued_with_debt?: boolean;
};

export type BulkTransitionFailure = {
  id: number;
  detail: string;
  code: string;
  rule: string;
};

export type BulkTransitionResult = {
  succeeded: number[];
  failed: BulkTransitionFailure[];
};

export type AssignTechnician = components["schemas"]["AssignTechnician"];
export type OpenWarrantyReturnWrite = Partial<components["schemas"]["OpenWarrantyReturn"]>;
export type PaginatedRepairOrderList = components["schemas"]["PaginatedRepairOrderListList"];
export type PaginatedOrderWorkList = components["schemas"]["PaginatedOrderWorkList"];
export type PaginatedOrderPartList = components["schemas"]["PaginatedOrderPartList"];
export type PaginatedStatusChangeList = components["schemas"]["PaginatedStatusChangeList"];
export type BoardResponse = components["schemas"]["BoardResponse"];
export type BoardColumn = components["schemas"]["BoardColumn"];
export type BoardOrder = components["schemas"]["BoardOrder"];
export type TechnicianOption = components["schemas"]["TechnicianOption"];

/* ——— Закупки (слой 05) ——— */

export type PurchaseStatus = components["schemas"]["DocumentStatusEnum"];
export type PurchaseListItem = components["schemas"]["PurchaseList"];
export type Purchase = components["schemas"]["PurchaseDetail"];
export type PurchaseItem = components["schemas"]["PurchaseItem"];
export type PurchaseItemWrite = components["schemas"]["PurchaseItemWrite"];
export type PurchaseWrite = components["schemas"]["PurchaseCreate"];
export type PurchaseUpdate = components["schemas"]["PatchedPurchaseUpdate"];
export type PurchaseVoidWrite = components["schemas"]["PurchaseVoid"];
export type PendingPurchaseItem = components["schemas"]["PendingPurchaseItem"];
export type PaginatedPurchaseList = components["schemas"]["PaginatedPurchaseListList"];
export type PaginatedPendingPurchaseItemList =
  components["schemas"]["PaginatedPendingPurchaseItemList"];

/* ——— Давальческий учёт (слой 07) ——— */

export type ClientReceiptStatus = components["schemas"]["ClientReceiptStatusEnum"];
export type ClientReceipt = components["schemas"]["ClientReceipt"];
export type ClientReceiptListItem = components["schemas"]["ClientReceiptList"];
export type ClientReceiptItem = components["schemas"]["ClientReceiptItem"];
export type ClientReceiptItemWrite = components["schemas"]["ClientReceiptItemWrite"];
export type ClientReceiptWrite = components["schemas"]["ClientReceiptCreate"];
export type PaginatedClientReceiptList = components["schemas"]["PaginatedClientReceiptListList"];

export type ClientStockRow = components["schemas"]["ClientStockRow"];
export type ClientStockMovement = components["schemas"]["ClientStockMovement"];
export type PaginatedClientStockRowList = components["schemas"]["PaginatedClientStockRowList"];
export type PaginatedClientStockMovementList =
  components["schemas"]["PaginatedClientStockMovementList"];

export type TakeForRepairWrite = components["schemas"]["TakeForRepair"];
export type ClientStockReturnWrite = components["schemas"]["ReturnToClient"];
export type ReceiveRemovedWrite = components["schemas"]["ReceiveRemoved"];
export type ClientStockTransferResult = components["schemas"]["ConsignmentTransferResponse"];
export type RemovedLot = components["schemas"]["RemovedLot"];

export type ClientConsignmentLine = components["schemas"]["ClientConsignmentLine"];
export type ClientConsignmentReport = components["schemas"]["ClientConsignmentReport"];

/* ——— Касса и оплаты (слой 08) ——— */

export type CashDirection = components["schemas"]["DirectionEnum"];
export type CashKind = components["schemas"]["CashTransactionKindEnum"];
export type PaymentMethod = components["schemas"]["MethodEnum"];
export type PaymentKind = components["schemas"]["PaymentKindEnum"];

export type OrderPayment = components["schemas"]["Payment"];
export type OrderPaymentWrite = components["schemas"]["PaymentCreate"];
export type OrderRefundWrite = components["schemas"]["Refund"];
export type OrderPaymentMutationResult = components["schemas"]["PaymentActionResponse"];
export type PaginatedOrderPaymentList = components["schemas"]["PaginatedPaymentList"];

export type CashTransaction = components["schemas"]["CashTransaction"];
export type CashManualWrite = components["schemas"]["CashManual"];
export type CashReverseWrite = components["schemas"]["CashReverse"];
export type PaginatedCashTransactionList = components["schemas"]["PaginatedCashTransactionList"];
export type CashShiftReport = components["schemas"]["CashShiftReport"];

/* ——— Продажи (слой 09) ——— */

export type SaleStatus = components["schemas"]["DocumentStatusEnum"];
export type SaleListItem = components["schemas"]["SaleList"];
export type Sale = components["schemas"]["SaleDetail"] & {
  /** Не в OpenAPI detail; UI показывает при наличии. */
  items_total?: string;
  paid?: string;
  refunded?: string;
};
export type SaleItem = components["schemas"]["SaleItem"];
/** Create с default-полями spectacular; вызов может слать частичный черновик. */
export type SaleWrite = Partial<components["schemas"]["SaleCreate"]> & {
  client?: number | null;
};
export type SaleUpdate = components["schemas"]["PatchedSaleUpdate"];
export type SaleItemWrite = components["schemas"]["SaleItemWrite"];
export type SaleItemAddResult = SaleItem | { count: number; results: SaleItem[] };
export type SalePostWrite = components["schemas"]["SalePost"];
export type SaleVoidWrite = components["schemas"]["SaleVoid"];
export type SaleReturnItemWrite = components["schemas"]["SaleReturnItemWrite"];
export type SaleReturnWrite = Omit<components["schemas"]["SaleReturnCreate"], "comment"> & {
  comment?: string;
};
export type SaleReturn = components["schemas"]["SaleReturnDetail"];
export type SaleReturnBrief = components["schemas"]["SaleReturnBrief"];
export type SalePaymentBrief = components["schemas"]["Payment"];
export type PaginatedSaleList = components["schemas"]["PaginatedSaleListList"];

/* ——— Подменный фонд (слой 10) ——— */

export type LoanerItemState = components["schemas"]["LoanerItemDetail"]["state"];
export type LoanerOrigin = components["schemas"]["OriginEnum"];
export type LoanerResolution = components["schemas"]["ResolutionEnum"];
export type DepositAction = components["schemas"]["DepositActionEnum"];

/** spectacular отдаёт current_holder как object; поля зафиксированы контрактом 10. */
export type LoanerCurrentHolder = {
  order_id: number;
  order_number: string;
  client_id: number;
  client_name: string;
  due_date: string;
  issue_id: number;
};

export type LoanerItemList = Omit<components["schemas"]["LoanerItemList"], "current_holder"> & {
  current_holder: LoanerCurrentHolder | null;
};
export type LoanerItem = Omit<components["schemas"]["LoanerItemDetail"], "current_holder"> & {
  current_holder: LoanerCurrentHolder | null;
};
export type LoanerIssueHistory = components["schemas"]["LoanerIssueHistory"];
export type PaginatedLoanerItemList = Omit<
  components["schemas"]["PaginatedLoanerItemListList"],
  "results"
> & {
  results: LoanerItemList[];
};
export type LoanerItemCreate = components["schemas"]["LoanerItemCreate"];
export type LoanerWriteOffWrite = components["schemas"]["WriteOff"];

export type LoanerRepairStatus = components["schemas"]["LoanerRepairStatusEnum"];
export type LoanerRepairPart = components["schemas"]["LoanerRepairPart"];
export type LoanerRepairWork = components["schemas"]["LoanerRepairWork"];
export type LoanerRepairListItem = components["schemas"]["LoanerRepairList"];
export type LoanerRepair = components["schemas"]["LoanerRepairDetail"];
export type PaginatedLoanerRepairList = components["schemas"]["PaginatedLoanerRepairListList"];
export type LoanerRepairCreate = Omit<components["schemas"]["LoanerRepairCreate"], "note"> & {
  note?: string;
};
export type LoanerRepairPartWrite = components["schemas"]["LoanerRepairPartWrite"];
export type LoanerRepairWorkWrite = components["schemas"]["LoanerRepairWorkWrite"];

export type OrderLoanerIssue = components["schemas"]["LoanerIssue"];
export type OrderLoanerListResponse = components["schemas"]["PaginatedLoanerIssueList"];
export type OrderLoanerIssueWrite = components["schemas"]["LoanerIssueCreate"];
export type LoanerReturnWrite = Omit<
  components["schemas"]["LoanerReturn"],
  "comment" | "needs_repair"
> & {
  comment?: string;
  needs_repair?: boolean;
};
export type LoanerExchangeWrite = Partial<components["schemas"]["LoanerExchange"]>;
export type LoanerLostWrite = components["schemas"]["LoanerLost"];
/** Ответ разрешения: схема LoanerIssue + поля заказа/партии с сервера. */
export type LoanerIssueActionResult = components["schemas"]["LoanerIssue"] & {
  state?: LoanerItemState;
  loaner_total?: string;
  total?: string;
  debt?: string;
  paid?: string;
  deposit_applied?: string;
  lot_id?: number;
};

export type LoanersOnHandLine = components["schemas"]["LoanerOnHandRow"];
/**
 * Пагинированный отчёт слоя 10 (`LoanersOnHandReportView`).
 * TODO(CS-23): `deposits_total` вне стандартной Paginated* схемы spectacular.
 */
export type LoanersOnHandPagedReport = components["schemas"]["PaginatedLoanerOnHandRowList"] & {
  deposits_total: string;
};

/* ——— Печать и сканер (слой 12) ——— */

export type LabelTemplate = components["schemas"]["LabelTemplateEnum"];
export type PrintJobStatus = components["schemas"]["PrintJobStatusEnum"];
export type PrintJob = components["schemas"]["PrintJob"];
export type PaginatedPrintJobList = components["schemas"]["PaginatedPrintJobList"];
export type LabelPrintWrite = components["schemas"]["LabelPrint"];
export type LabelPrintBatchWrite = components["schemas"]["LabelPrintBatch"];
export type LabelPrintBatchResult = components["schemas"]["PrintJobBatchResponse"];
export type ScanResult = components["schemas"]["ScanResult"];
export type ScanObjectType = components["schemas"]["LabelTemplateEnum"];
export type PrinterActionResult = components["schemas"]["PrinterCommandResult"] & {
  /** Путь LABEL_PRINTER_DEVICE, если API отдаёт. */
  device?: string;
};

/* ——— Разборки (слой 11) ——— */

export type TeardownStatus = components["schemas"]["DocumentStatusEnum"];
export type TeardownListItem = components["schemas"]["TeardownList"];
export type Teardown = components["schemas"]["TeardownDetail"];
export type TeardownItem = components["schemas"]["TeardownItem"];
export type TeardownWrite = components["schemas"]["TeardownCreate"];
export type TeardownUpdate = components["schemas"]["PatchedTeardownUpdate"];
export type TeardownItemWrite = components["schemas"]["TeardownItemWrite"];
export type TeardownItemUpdate = components["schemas"]["PatchedTeardownItemUpdate"];
export type TeardownVoidWrite = components["schemas"]["TeardownVoid"];
export type TeardownAllocationPreview = components["schemas"]["TeardownAllocationPreview"];
export type TeardownAllocationPreviewLine = components["schemas"]["TeardownAllocationLine"];
export type PaginatedTeardownList = components["schemas"]["PaginatedTeardownListList"];

/* ——— Отчёты (слой 14) ——— */

export type ReportName = operations["v1_reports_retrieve"]["parameters"]["path"]["name"];

export type DashboardTile = components["schemas"]["DashboardTile"];
export type DashboardReport = components["schemas"]["DashboardReport"];

export type OrdersByStatusRow = components["schemas"]["OrdersByStatusRow"];
export type OrdersByStatusReport = components["schemas"]["OrdersByStatusReport"];

export type OverdueOrderRow = components["schemas"]["OverdueOrderRow"];
export type OverdueOrdersReport = components["schemas"]["OverdueOrdersReport"];

export type AvgRepairTimeRow = components["schemas"]["AvgRepairTimeRow"];
export type AvgRepairTimeReport = components["schemas"]["AvgRepairTimeReport"];

export type TechnicianOutputRow = components["schemas"]["TechnicianOutputRow"];
export type TechnicianOutputReport = components["schemas"]["TechnicianOutputReport"];

/** Отчёт слоя 14 через NamedReportView (без пагинации). */
export type LoanersOnHandReport = components["schemas"]["LoanersOnHandReport"];

export type RevenueReport = components["schemas"]["RevenueReport"];

export type MarginDirectionRow = components["schemas"]["MarginDirectionRow"];
export type GrossMarginReport = components["schemas"]["GrossMarginReport"];

export type CashPeriodReport = components["schemas"]["CashPeriodReport"];

export type PurchaseExpenseRow = components["schemas"]["PurchaseExpenseRow"];
export type PurchaseExpensesReport = components["schemas"]["PurchaseExpensesReport"];

export type StockBalanceRow = components["schemas"]["StockBalanceRow"];
export type StockBalancesReport = components["schemas"]["StockBalancesReport"];

export type BelowMinStockRow = components["schemas"]["BelowMinStockRow"];
export type BelowMinStockReport = components["schemas"]["BelowMinStockReport"];

export type StaleLotRow = components["schemas"]["StaleLotRow"];
export type StaleLotsReport = components["schemas"]["StaleLotsReport"];

export type PartsConsumptionRow = components["schemas"]["PartsConsumptionRow"];
export type PartsConsumptionReport = components["schemas"]["PartsConsumptionReport"];

export type ClientStockReportRow = components["schemas"]["ClientStockReportRow"];
export type ClientStockReport = components["schemas"]["ClientStockReport"];

export type ClientRepairHistoryRow = components["schemas"]["ClientRepairHistoryRow"];
export type ClientRepairHistoryReport = components["schemas"]["ClientRepairHistoryReport"];

export type NamedReport = components["schemas"]["NamedReport"];
