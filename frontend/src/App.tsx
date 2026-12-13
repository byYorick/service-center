import { lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "@/auth/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { RoleGate } from "@/components/RoleGate";
import { AppLayout } from "@/layout/AppLayout";
import { HomePage } from "@/pages/HomePage";
import { LoginPage } from "@/pages/LoginPage";
import { ClientDetailPage } from "@/pages/clients/ClientDetailPage";
import { ClientsPage } from "@/pages/clients/ClientsPage";
import { OrderCreatePage } from "@/pages/orders/OrderCreatePage";
import { OrderIssuePage } from "@/pages/orders/OrderIssuePage";
import { OrdersPage } from "@/pages/orders/OrdersPage";
import { PurchaseDetailPage } from "@/pages/purchases/PurchaseDetailPage";
import { PurchasesPage } from "@/pages/purchases/PurchasesPage";
import { CompanySettingsPage } from "@/pages/settings/CompanySettingsPage";
import { InventoriesPage } from "@/pages/stock/InventoriesPage";
import { InventoryDetailPage } from "@/pages/stock/InventoryDetailPage";
import { LotDetailPage } from "@/pages/stock/LotDetailPage";
import { StorageLocationDetailPage } from "@/pages/stock/StorageLocationDetailPage";
import { StorageLocationsPage } from "@/pages/stock/StorageLocationsPage";
import { StockPage } from "@/pages/stock/StockPage";
import { TransferPage } from "@/pages/stock/TransferPage";
import { WarehouseOpsRoute } from "@/pages/stock/WarehouseOpsRoute";
import { OpeningStockPage } from "@/pages/stock/OpeningStockPage";
import { WriteOffPage } from "@/pages/stock/WriteOffPage";
import { SuppliersPage } from "@/pages/suppliers/SuppliersPage";
import { UsersPage } from "@/pages/users/UsersPage";
import { WorkTypesPage } from "@/pages/workTypes/WorkTypesPage";
import {
  PERM_ADD_PURCHASE,
  PERM_ADD_SALE,
  PERM_ADD_REPAIR_ORDER,
  PERM_VIEW_PURCHASE,
  PERM_VIEW_SALE,
  PERM_VIEW_USERS,
} from "@/shared/permissions";
import { ClientReceiptCreatePage } from "@/pages/clients/ClientReceiptCreatePage";
import { ClientReceiptDetailPage } from "@/pages/clients/ClientReceiptDetailPage";
import { ClientStockReconciliationPage } from "@/pages/clients/ClientStockReconciliationPage";
import { CashPage } from "@/pages/cash/CashPage";
import { CashShiftReportPage } from "@/pages/cash/CashShiftReportPage";
import { SaleDetailPage } from "@/pages/sales/SaleDetailPage";
import { SalesPage } from "@/pages/sales/SalesPage";
import { LoanerDetailPage } from "@/pages/loaners/LoanerDetailPage";
import { LoanersOnHandPage } from "@/pages/loaners/LoanersOnHandPage";
import { LoanersPage } from "@/pages/loaners/LoanersPage";
import { TeardownDetailPage } from "@/pages/teardowns/TeardownDetailPage";
import { TeardownsPage } from "@/pages/teardowns/TeardownsPage";
import { PrintJobsPage } from "@/pages/printing/PrintJobsPage";
import { PrintSettingsPage } from "@/pages/printing/PrintSettingsPage";
import { ReportsPage } from "@/pages/reports/ReportsPage";

const OrderDetailPage = lazy(() =>
  import("@/pages/orders/OrderDetailPage").then((module) => ({ default: module.OrderDetailPage })),
);
const PartsPage = lazy(() =>
  import("@/pages/parts/PartsPage").then((module) => ({ default: module.PartsPage })),
);
const RepairCasesPage = lazy(() =>
  import("@/pages/knowledge/RepairCasesPage").then((module) => ({
    default: module.RepairCasesPage,
  })),
);
const EquipmentPage = lazy(() =>
  import("@/pages/equipment/EquipmentPage").then((module) => ({ default: module.EquipmentPage })),
);
const ProcurementPage = lazy(() =>
  import("@/pages/procurement/ProcurementPage").then((module) => ({
    default: module.ProcurementPage,
  })),
);
const ReportViewPage = lazy(() =>
  import("@/pages/reports/ReportViewPage").then((module) => ({ default: module.ReportViewPage })),
);

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <ProtectedRoute>
                <AppLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<HomePage />} />
            <Route
              path="users"
              element={
                <ProtectedRoute permission={PERM_VIEW_USERS}>
                  <UsersPage />
                </ProtectedRoute>
              }
            />
            {/* Справочники: чтение — любой аутентифицированный (контракт 03). */}
            <Route path="clients" element={<ClientsPage />} />
            <Route path="clients/:id" element={<ClientDetailPage />} />

            <Route path="clients/:id/receipts/new" element={<ClientReceiptCreatePage />} />
            <Route path="clients/:id/receipts/:receiptId" element={<ClientReceiptDetailPage />} />
            <Route
              path="clients/:id/stock/reconciliation"
              element={<ClientStockReconciliationPage />}
            />
            <Route path="parts" element={<PartsPage />} />
            <Route path="work-types" element={<WorkTypesPage />} />
            <Route path="suppliers" element={<SuppliersPage />} />
            <Route path="settings/company" element={<CompanySettingsPage />} />
            {/* Заказ-наряды (контракт 06): мастер — только свои на сервере (BR-40). */}
            <Route path="orders" element={<OrdersPage />} />
            <Route
              path="orders/intake"
              element={
                <ProtectedRoute permission={PERM_ADD_REPAIR_ORDER}>
                  <OrderCreatePage />
                </ProtectedRoute>
              }
            />
            <Route path="orders/new" element={<Navigate to="/orders/intake" replace />} />
            <Route
              path="orders/issue"
              element={
                <ProtectedRoute permission={PERM_ADD_REPAIR_ORDER}>
                  <OrderIssuePage />
                </ProtectedRoute>
              }
            />
            <Route path="orders/:id" element={<OrderDetailPage />} />
            <Route path="procurement" element={<ProcurementPage />} />
            <Route path="equipment" element={<EquipmentPage />} />
            <Route path="knowledge" element={<RepairCasesPage />} />
            {/* Закупки (контракт 05). */}
            <Route
              path="purchases"
              element={
                <RoleGate permission={PERM_VIEW_PURCHASE}>
                  <PurchasesPage />
                </RoleGate>
              }
            />
            <Route
              path="purchases/new"
              element={
                <RoleGate permission={PERM_ADD_PURCHASE}>
                  <PurchaseDetailPage />
                </RoleGate>
              }
            />
            <Route
              path="purchases/:id"
              element={
                <RoleGate permission={PERM_VIEW_PURCHASE}>
                  <PurchaseDetailPage />
                </RoleGate>
              }
            />
            {/* Склад (контракт 04): остатки — всем; операции — storekeeper/admin. */}
            <Route path="stock" element={<StockPage />} />
            <Route path="stock/locations" element={<StorageLocationsPage />} />
            <Route path="stock/locations/:id" element={<StorageLocationDetailPage />} />
            <Route path="stock/lots/:id" element={<LotDetailPage />} />
            <Route
              path="stock/transfers"
              element={
                <WarehouseOpsRoute>
                  <TransferPage />
                </WarehouseOpsRoute>
              }
            />
            <Route
              path="stock/openings"
              element={
                <WarehouseOpsRoute>
                  <OpeningStockPage />
                </WarehouseOpsRoute>
              }
            />
            <Route
              path="stock/write-offs"
              element={
                <WarehouseOpsRoute>
                  <WriteOffPage />
                </WarehouseOpsRoute>
              }
            />
            <Route
              path="stock/inventories"
              element={
                <WarehouseOpsRoute>
                  <InventoriesPage />
                </WarehouseOpsRoute>
              }
            />
            <Route
              path="stock/inventories/:id"
              element={
                <WarehouseOpsRoute>
                  <InventoryDetailPage />
                </WarehouseOpsRoute>
              }
            />
            {/* Касса и отчёт за смену (контракт 08). */}
            <Route path="cash" element={<CashPage />} />
            <Route path="reports/cash-shift" element={<CashShiftReportPage />} />
            {/* Продажи (контракт 09). */}
            <Route
              path="sales"
              element={
                <RoleGate permission={PERM_VIEW_SALE}>
                  <SalesPage />
                </RoleGate>
              }
            />
            <Route
              path="sales/new"
              element={
                <RoleGate permission={PERM_ADD_SALE}>
                  <SaleDetailPage />
                </RoleGate>
              }
            />
            <Route
              path="sales/:id"
              element={
                <RoleGate permission={PERM_VIEW_SALE}>
                  <SaleDetailPage />
                </RoleGate>
              }
            />
            {/* Подменный фонд (контракт 10). */}
            <Route path="loaners" element={<LoanersPage />} />
            <Route path="loaners/:id" element={<LoanerDetailPage />} />
            <Route path="reports/loaners-on-hand" element={<LoanersOnHandPage />} />
            {/* Разборки (контракт 11). */}
            <Route
              path="teardowns"
              element={
                <RoleGate permission="trade.view_teardown">
                  <TeardownsPage />
                </RoleGate>
              }
            />
            <Route
              path="teardowns/new"
              element={
                <RoleGate permission="trade.add_teardown">
                  <TeardownDetailPage />
                </RoleGate>
              }
            />
            <Route
              path="teardowns/:id"
              element={
                <RoleGate permission="trade.view_teardown">
                  <TeardownDetailPage />
                </RoleGate>
              }
            />
            {/* Печать и сканер (контракт 12). */}
            <Route path="print-jobs" element={<PrintJobsPage />} />
            <Route path="settings/printing" element={<PrintSettingsPage />} />
            {/* Отчёты и дашборд (контракт 14). Append only — не трогать маршруты 13. */}
            <Route path="reports" element={<ReportsPage />} />
            <Route path="reports/:name" element={<ReportViewPage />} />
            {/* Совместимость с tiles[].href дашборда (selectors/dashboard.py). */}
            <Route
              path="loaners/on-hand"
              element={<Navigate to="/reports/loaners-on-hand" replace />}
            />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}
