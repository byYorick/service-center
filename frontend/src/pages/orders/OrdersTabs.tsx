import { Tabs } from "antd";
import "./Repair.css";
import { useMemo } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import { canCreateOrder, canIssueOrders } from "@/shared/permissions";

export type OrdersTabKey = "intake" | "orders" | "issue";

function tabFromPath(pathname: string): OrdersTabKey {
  if (pathname.startsWith("/orders/intake") || pathname === "/orders/new") {
    return "intake";
  }
  if (pathname.startsWith("/orders/issue")) {
    return "issue";
  }
  return "orders";
}

const TAB_PATH: Record<OrdersTabKey, string> = {
  intake: "/orders/intake",
  orders: "/orders",
  issue: "/orders/issue",
};

/**
 * Вкладки раздела заказов: приёмка / очередь / выдача.
 */
export function OrdersTabs() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { role, permissions } = useAuth();
  const active = tabFromPath(pathname);

  const items = useMemo(() => {
    const next: { key: OrdersTabKey; label: string }[] = [];
    if (canCreateOrder(role, permissions)) {
      next.push({ key: "intake", label: "Приёмка" });
    }
    next.push({ key: "orders", label: "Заказы" });
    if (canIssueOrders(role, permissions)) {
      next.push({ key: "issue", label: "Выдача" });
    }
    return next;
  }, [role, permissions]);

  if (items.length < 2) {
    return null;
  }

  return (
    <Tabs
      activeKey={items.some((item) => item.key === active) ? active : items[0].key}
      onChange={(key) => navigate(TAB_PATH[key as OrdersTabKey])}
      items={items.map((item) => ({ key: item.key, label: item.label }))}
      className="repair-tabs"
    />
  );
}
