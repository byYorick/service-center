import { Timing } from "./Review";
import { OrderLink } from "./OrderLink";
import { Alert, Card, Empty, Flex, Space, Spin, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { getApiErrorDetail } from "@/api/errors";
import type { BoardColumn, BoardOrder, OrderStatus, OrderUrgency } from "@/api/types";
import { ORDER_STATUS_LABELS, ORDER_URGENCY_LABELS } from "@/shared/labels";

type Props = {
  columns: BoardColumn[] | undefined;
  loading: boolean;
  error: unknown;
  /** При status_group=open скрываем колонки закрытых статусов. */
  hideClosedColumns?: boolean;
};

const CLOSED_BOARD_STATUSES = new Set<string>(["issued", "declined", "irreparable"]);

function BoardCard({ order }: { order: BoardOrder }) {
  return (
    <OrderLink to={`/orders/${order.id}`} style={{ display: "block", color: "inherit" }}>
      <Card
        size="small"
        hoverable
        style={{
          borderColor: order.is_overdue ? "#ff4d4f" : undefined,
        }}
      >
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          <Flex justify="space-between" gap={8} wrap="wrap">
            <Typography.Text strong>{order.number}</Typography.Text>
            <Space size={4} wrap>
              {order.urgency === "urgent" ? (
                <Tag color="magenta">{ORDER_URGENCY_LABELS[order.urgency as OrderUrgency]}</Tag>
              ) : null}
              <Timing value={order.timing} />
              {order.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
            </Space>
          </Flex>
          <Typography.Text>{order.client_name}</Typography.Text>
          <Typography.Text type="secondary">
            {order.technician_name || "Без мастера"}
          </Typography.Text>
          <Typography.Text type={order.is_overdue ? "danger" : "secondary"}>
            {order.promised_at
              ? `Срок: ${dayjs(order.promised_at).format("DD.MM.YYYY HH:mm")}`
              : "Срок не указан"}
          </Typography.Text>
        </Space>
      </Card>
    </OrderLink>
  );
}

function BoardColumnView({ column }: { column: BoardColumn }) {
  const status = column.status as OrderStatus;
  return (
    <div
      style={{
        minWidth: 260,
        width: 280,
        flex: "0 0 auto",
        background: "rgba(0,0,0,0.02)",
        borderRadius: 8,
        padding: 12,
      }}
    >
      <Flex justify="space-between" align="center" style={{ marginBottom: 12 }}>
        <Typography.Text strong>
          {column.label || ORDER_STATUS_LABELS[status] || column.status}
        </Typography.Text>
        <Tag>{column.orders.length}</Tag>
      </Flex>
      <Space direction="vertical" size="small" style={{ width: "100%" }}>
        {column.orders.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Пусто" />
        ) : (
          column.orders.map((order) => <BoardCard key={order.id} order={order} />)
        )}
      </Space>
    </div>
  );
}

/**
 * Доска заказов по статусам: обзор и переход в карточку (переходы — только там).
 */
export function OrdersBoard({ columns, loading, error, hideClosedColumns = false }: Props) {
  if (loading && !columns) {
    return <Spin />;
  }
  if (error) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(error, "Не удалось загрузить доску заказов")}
      />
    );
  }
  if (!columns?.length) {
    return <Empty description="Нет колонок доски" />;
  }

  const visible = hideClosedColumns
    ? columns.filter((column) => !CLOSED_BOARD_STATUSES.has(column.status))
    : columns;

  return (
    <div id="orders-board" style={{ overflowX: "auto", paddingBottom: 8 }}>
      <Flex gap={12} align="flex-start">
        {visible.map((column) => (
          <BoardColumnView key={column.status} column={column} />
        ))}
      </Flex>
    </div>
  );
}
