import { Result, Button, Spin } from "antd";
import { lazy, Suspense } from "react";
import {
  createBrowserRouter,
  createRoutesFromElements,
  RouterProvider,
  Outlet,
  Navigate,
  Route,
} from "react-router-dom";
import { AuthProvider } from "@/auth/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { RoleGate } from "@/components/RoleGate";
const AppLayout = lazy(() =>
  import("@/layout/AppLayout").then((module) => ({ default: module.AppLayout })),
);
const HomePage = lazy(() =>
  import("@/pages/HomePage").then((module) => ({ default: module.HomePage })),
);
const LoginPage = lazy(() =>
  import("@/pages/LoginPage").then((module) => ({ default: module.LoginPage })),
);
const ClientDetailPage = lazy(() =>
  import("@/pages/clients/ClientDetailPage").then((module) => ({
    default: module.ClientDetailPage,
  })),
);
const ClientsPage = lazy(() =>
  import("@/pages/clients/ClientsPage").then((module) => ({ default: module.ClientsPage })),
);
const OrderCreatePage = lazy(() =>
  import("@/pages/orders/OrderCreatePage").then((module) => ({ default: module.OrderCreatePage })),
);
const OrderIssuePage = lazy(() =>
  import("@/pages/orders/OrderIssuePage").then((module) => ({ default: module.OrderIssuePage })),
);
const OrdersPage = lazy(() =>
  import("@/pages/orders/OrdersPage").then((module) => ({ default: module.OrdersPage })),
);
const PurchaseDetailPage = lazy(() =>
  import("@/pages/purchases/PurchaseDetailPage").then((module) => ({
    default: module.PurchaseDetailPage,
  })),
);
const PurchasesPage = lazy(() =>
  import("@/pages/purchases/PurchasesPage").then((module) => ({ default: module.PurchasesPage })),
);
const CompanySettingsPage = lazy(() =>
  import("@/pages/settings/CompanySettingsPage").then((module) => ({
    default: module.CompanySettingsPage,
  })),
);
const CameraSettingsPage = lazy(() =>
  import("@/pages/settings/CameraSettingsPage").then((module) => ({
    default: module.CameraSettingsPage,
  })),
);
const InventoriesPage = lazy(() =>
  import("@/pages/stock/InventoriesPage").then((module) => ({ default: module.InventoriesPage })),
);
const InventoryDetailPage = lazy(() =>
  import("@/pages/stock/InventoryDetailPage").then((module) => ({
    default: module.InventoryDetailPage,
  })),
);
const LotDetailPage = lazy(() =>
  import("@/pages/stock/LotDetailPage").then((module) => ({ default: module.LotDetailPage })),
);
const StorageLocationDetailPage = lazy(() =>
  import("@/pages/stock/StorageLocationDetailPage").then((module) => ({
    default: module.StorageLocationDetailPage,
  })),
);
const StorageLocationsPage = lazy(() =>
  import("@/pages/stock/StorageLocationsPage").then((module) => ({
    default: module.StorageLocationsPage,
  })),
);
const StockPage = lazy(() =>
  import("@/pages/stock/StockPage").then((module) => ({ default: module.StockPage })),
);
const TransferPage = lazy(() =>
  import("@/pages/stock/TransferPage").then((module) => ({ default: module.TransferPage })),
);
import { WarehouseOpsRoute } from "@/pages/stock/WarehouseOpsRoute";
const OpeningStockPage = lazy(() =>
  import("@/pages/stock/OpeningStockPage").then((module) => ({ default: module.OpeningStockPage })),
);
const WriteOffPage = lazy(() =>
  import("@/pages/stock/WriteOffPage").then((module) => ({ default: module.WriteOffPage })),
);
const SuppliersPage = lazy(() =>
  import("@/pages/suppliers/SuppliersPage").then((module) => ({ default: module.SuppliersPage })),
);
const UsersPage = lazy(() =>
  import("@/pages/users/UsersPage").then((module) => ({ default: module.UsersPage })),
);
const WorkTypesPage = lazy(() =>
  import("@/pages/workTypes/WorkTypesPage").then((module) => ({ default: module.WorkTypesPage })),
);
import {
  PERM_ADD_PURCHASE,
  PERM_ADD_SALE,
  PERM_ADD_REPAIR_ORDER,
  PERM_VIEW_PURCHASE,
  PERM_VIEW_SALE,
  PERM_VIEW_USERS,
} from "@/shared/permissions";
const ClientReceiptCreatePage = lazy(() =>
  import("@/pages/clients/ClientReceiptCreatePage").then((module) => ({
    default: module.ClientReceiptCreatePage,
  })),
);
const ClientReceiptDetailPage = lazy(() =>
  import("@/pages/clients/ClientReceiptDetailPage").then((module) => ({
    default: module.ClientReceiptDetailPage,
  })),
);
const ClientStockReconciliationPage = lazy(() =>
  import("@/pages/clients/ClientStockReconciliationPage").then((module) => ({
    default: module.ClientStockReconciliationPage,
  })),
);
const CashPage = lazy(() =>
  import("@/pages/cash/CashPage").then((module) => ({ default: module.CashPage })),
);
const CashShiftReportPage = lazy(() =>
  import("@/pages/cash/CashShiftReportPage").then((module) => ({
    default: module.CashShiftReportPage,
  })),
);
const SaleDetailPage = lazy(() =>
  import("@/pages/sales/SaleDetailPage").then((module) => ({ default: module.SaleDetailPage })),
);
const SalesPage = lazy(() =>
  import("@/pages/sales/SalesPage").then((module) => ({ default: module.SalesPage })),
);
const LoanerDetailPage = lazy(() =>
  import("@/pages/loaners/LoanerDetailPage").then((module) => ({
    default: module.LoanerDetailPage,
  })),
);
const LoanersOnHandPage = lazy(() =>
  import("@/pages/loaners/LoanersOnHandPage").then((module) => ({
    default: module.LoanersOnHandPage,
  })),
);
const LoanersPage = lazy(() =>
  import("@/pages/loaners/LoanersPage").then((module) => ({ default: module.LoanersPage })),
);
const TeardownDetailPage = lazy(() =>
  import("@/pages/teardowns/TeardownDetailPage").then((module) => ({
    default: module.TeardownDetailPage,
  })),
);
const TeardownsPage = lazy(() =>
  import("@/pages/teardowns/TeardownsPage").then((module) => ({ default: module.TeardownsPage })),
);
const PrintJobsPage = lazy(() =>
  import("@/pages/printing/PrintJobsPage").then((module) => ({ default: module.PrintJobsPage })),
);
const PrintSettingsPage = lazy(() =>
  import("@/pages/printing/PrintSettingsPage").then((module) => ({
    default: module.PrintSettingsPage,
  })),
);
const ReportsPage = lazy(() =>
  import("@/pages/reports/ReportsPage").then((module) => ({ default: module.ReportsPage })),
);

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

const router = createBrowserRouter(
  createRoutesFromElements(
    <Route
      element={
        <AuthProvider>
          <Suspense fallback={<Spin fullscreen size="large" tip="Загрузка…" />}>
            <Outlet />
          </Suspense>
        </AuthProvider>
      }
      errorElement={
        <Result
          status="error"
          title="Не удалось открыть страницу"
          subTitle="Проверьте соединение и повторите загрузку."
          extra={
            <Button type="primary" onClick={() => window.location.reload()}>
              Повторить загрузку
            </Button>
          }
        />
      }
    >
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
        <Route path="settings/cameras" element={<CameraSettingsPage />} />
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
    </Route>,
  ),
);
export default function App() {
  return <RouterProvider router={router} />;
}
