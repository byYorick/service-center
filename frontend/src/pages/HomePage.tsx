import { Alert, Card, Col, Row, Space, Spin, Statistic, Typography } from "antd";
import { CheckCircleOutlined, InboxOutlined, ToolOutlined } from "@ant-design/icons";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useOrders } from "@/api/hooks/useOrders";
import { useDashboard } from "@/api/hooks/useReports";
import { useHealth } from "@/api/hooks/useHealth";
import { useAuth } from "@/auth/useAuth";
import {
  ROLE_LABELS,
  PERM_VIEW_PURCHASE,
  canCreateOrder,
  canIssueOrders,
  canWorkOrders,
} from "@/shared/permissions";
import { formatMoney } from "@/shared/money";

function tileDisplayValue(key: string, value: string): string {
  if (key === "revenue_today") {
    return formatMoney(value);
  }
  return value;
}

type QuickAction = {
  key: string;
  title: string;
  description: string;
  href: string;
  icon: ReactNode;
  count?: string;
};

/**
 * Главная: ролевые быстрые действия + плитки дашборда (один GET /reports/dashboard).
 */
export function HomePage() {
  const { me, role, permissions } = useAuth();
  const health = useHealth();
  const dashboard = useDashboard();
  const roleLabel = me?.role ? (ROLE_LABELS[me.role] ?? me.role) : "без роли";

  const tileByKey = new Map((dashboard.data?.tiles ?? []).map((tile) => [tile.key, tile]));

  const personal = useOrders(
    { technician: me?.id, status_group: "open", page_size: 1 },
    { enabled: role === "technician" && !!me?.id },
  );
  const actions: QuickAction[] = [];
  function shortcut(title: string, description: string, href: string) {
    actions.push({
      key: href,
      title,
      description,
      href,
      icon: <InboxOutlined style={{ fontSize: 28 }} />,
    });
  }
  if (role === "storekeeper") {
    shortcut("Номенклатура", "Поиск по артикулу или MPN", "/parts");
    shortcut("Остатки", "Наличие, резервы и хранение", "/stock");
    if (permissions.includes(PERM_VIEW_PURCHASE))
      shortcut("Закупки", "Поступления на склад", "/purchases");
  }
  if (role === "receptionist") shortcut("Клиенты", "Найти клиента и оборудование", "/clients");
  if (canCreateOrder(role, permissions)) {
    actions.push({
      key: "intake",
      title: "Приёмка",
      description: "Принять оборудование в ремонт",
      href: "/orders/intake",
      icon: <InboxOutlined style={{ fontSize: 28 }} />,
    });
  }
  if (role !== "storekeeper" && canWorkOrders(role, permissions)) {
    actions.push({
      key: "repair",
      title: "Ремонт",
      description: role === "technician" ? "Мои заказы в работе" : "Очередь ремонта",
      href: "/orders?view=board&status_group=open",
      icon: <ToolOutlined style={{ fontSize: 28 }} />,
      count:
        role === "technician"
          ? personal.data?.count.toString()
          : tileByKey.get("orders_in_progress")?.value,
    });
  }
  if (role === "admin") {
    shortcut("Выданы с долгом", "Заказы с разрешением на выдачу", "/orders?issued_with_debt=true");
    shortcut("Просрочено", "Проверить сроки", "/orders?overdue=true");
    shortcut("Дефицит", "Позиции ниже минимума", "/reports/below-min-stock");
  }
  if (role === "technician") {
    shortcut("Срочные", "Мои срочные заказы", "/orders?urgency=urgent&status_group=open");
    shortcut("Просрочено", "Мои заказы сверх срока", "/orders?overdue=true&status_group=open");
    shortcut("Ожидание запчастей", "Проверить потребности", "/orders?status=awaiting_parts");
    shortcut("Испытания", "Заказы на контроле качества", "/orders?status=quality_check");
  }
  if (canIssueOrders(role, permissions)) {
    actions.push({
      key: "issue",
      title: "Выдача",
      description: "Готовые к выдаче заказы",
      href: "/orders/issue",
      icon: <CheckCircleOutlined style={{ fontSize: 28 }} />,
      count: tileByKey.get("orders_ready")?.value,
    });
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          Добро пожаловать
          {me?.full_name || me?.username ? `, ${me.full_name || me.username}` : ""}
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          Роль: {roleLabel}. Выберите действие или откройте меню.
        </Typography.Paragraph>
      </div>

      {actions.length > 0 ? (
        <div>
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            Быстрые действия
          </Typography.Title>
          <Row gutter={[16, 16]}>
            {actions.map((action) => (
              <Col key={action.key} xs={24} sm={12} lg={8}>
                <Link to={action.href} style={{ display: "block", height: "100%" }}>
                  <Card hoverable style={{ height: "100%" }}>
                    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
                      <Space
                        align="start"
                        style={{ width: "100%", justifyContent: "space-between" }}
                      >
                        {action.icon}
                        {action.count != null ? (
                          <Typography.Text type="secondary" style={{ fontSize: 24 }}>
                            {action.count}
                          </Typography.Text>
                        ) : null}
                      </Space>
                      <div>
                        <Typography.Title level={4} style={{ margin: 0 }}>
                          {action.title}
                        </Typography.Title>
                        <Typography.Text type="secondary">{action.description}</Typography.Text>
                      </div>
                    </Space>
                  </Card>
                </Link>
              </Col>
            ))}
          </Row>
        </div>
      ) : null}

      {dashboard.isError ? (
        <Alert
          type="warning"
          showIcon
          message={getApiErrorDetail(dashboard.error, "Не удалось загрузить дашборд")}
        />
      ) : null}

      {dashboard.isFetching && !dashboard.data ? <Spin /> : null}

      {dashboard.data?.tiles?.length ? (
        <div>
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            Сводка
          </Typography.Title>
          <Row gutter={[16, 16]}>
            {dashboard.data.tiles
              .filter((tile) => role !== "technician" || !tile.key.startsWith("orders_"))
              .map((tile) => (
                <Col key={tile.key} xs={24} sm={12} lg={8}>
                  <Link to={tile.href} style={{ display: "block", height: "100%" }}>
                    <Card hoverable size="small" style={{ height: "100%" }}>
                      <Statistic
                        title={
                          tile.key === "orders_in_progress"
                            ? "Все заказы центра в работе"
                            : tile.title
                        }
                        value={tileDisplayValue(tile.key, tile.value)}
                      />
                    </Card>
                  </Link>
                </Col>
              ))}
          </Row>
        </div>
      ) : null}

      {health.isError && (
        <Alert type="warning" showIcon message="Не удалось получить состояние API" />
      )}
      {health.data && (
        <Alert
          type={health.data.database ? "success" : "error"}
          showIcon
          message={`API: ${health.data.status}, база: ${health.data.database ? "доступна" : "недоступна"}`}
        />
      )}
    </Space>
  );
}
