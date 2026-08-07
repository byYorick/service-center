import { Alert } from "antd";
import type { ReactNode } from "react";
import { useAuth } from "@/auth/useAuth";
import { canOperateWarehouse } from "@/shared/permissions";

/** Маршрут операций склада: storekeeper / admin (контракт 04). */
export function WarehouseOpsRoute({ children }: { children: ReactNode }) {
  const { role, permissions, isLoadingMe } = useAuth();

  if (isLoadingMe) {
    return null;
  }

  if (!canOperateWarehouse(role, permissions)) {
    return <Alert type="warning" showIcon message="Недостаточно прав для складских операций" />;
  }

  return <>{children}</>;
}
