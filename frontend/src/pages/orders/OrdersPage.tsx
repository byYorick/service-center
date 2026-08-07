import { Input, Select, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import { useOrders } from "@/api/hooks/useOrders";
import { useUsers } from "@/api/hooks/useUsers";
import type { OrderListItem, OrderStatus, OrderUrgency } from "@/api/types";
import { asRole } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { ORDER_STATUS_LABELS, ORDER_STATUS_OPTIONS, ORDER_URGENCY_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";

const FILTER_KEYS = ["status", "technician", "client", "overdue"];

function statusColor(status: OrderStatus): string | undefined {
  switch (status) {
    case "ready":
      return "success";
    case "issued":
      return "default";
    case "declined":
    case "irreparable":
      return "error";
    case "awaiting_parts":
      return "warning";
    case "in_repair":
      return "processing";
    default:
      return "blue";
  }
}

export function OrdersPage() {
  const { role, me } = useAuth();
  const isTechnician = role === "technician";
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });

  // Мастер: UI не предлагает чужих заказов; queryset на сервере — источник правды (BR-40).
  const listParams = isTechnician ? { ...apiParams, technician: me?.id } : apiParams;

  const listQuery = useOrders(listParams);
  const usersQuery = useUsers({ enabled: !isTechnician });
  const technicians = (usersQuery.data?.results ?? []).filter(
    (user) => asRole(user.role) === "technician",
  );

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Заказы
        </Typography.Title>
        {/* TODO(слой 06): экран приёма оборудования + доска по статусам */}
      </Space>

      <DataTable<OrderListItem>
        rowKey="id"
        loading={listQuery.isLoading}
        error={listQuery.error}
        dataSource={listQuery.data?.results}
        total={listQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Заказы не найдены"
        emptyDescription="Измените фильтры или выполните приём оборудования"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Номер, клиент, телефон, S/N, штрихкод"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 320 }}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 200 }}
              value={params.filters.status}
              options={ORDER_STATUS_OPTIONS}
              onChange={(value) => setFilter("status", value)}
            />
            {!isTechnician ? (
              <Select
                allowClear
                placeholder="Мастер"
                style={{ width: 200 }}
                value={params.filters.technician}
                options={technicians.map((user) => ({
                  value: String(user.id),
                  label: user.full_name || user.username,
                }))}
                onChange={(value) => setFilter("technician", value)}
                loading={usersQuery.isLoading}
              />
            ) : null}
            {!isTechnician ? (
              <div style={{ width: 220 }}>
                <EntitySelect
                  entity="client"
                  value={params.filters.client ? Number.parseInt(params.filters.client, 10) : null}
                  onChange={(value) => setFilter("client", value != null ? String(value) : null)}
                  placeholder="Клиент"
                />
              </div>
            ) : null}
            <Select
              allowClear
              placeholder="Просрочка"
              style={{ width: 160 }}
              value={params.filters.overdue}
              options={[
                { value: "true", label: "Только просроченные" },
                { value: "false", label: "Без просрочки" },
              ]}
              onChange={(value) => setFilter("overdue", value)}
            />
          </Space>
        }
        columns={[
          {
            title: "Номер",
            dataIndex: "number",
            sorter: true,
            render: (number: string, record) => <Link to={`/orders/${record.id}`}>{number}</Link>,
          },
          {
            title: "Статус",
            dataIndex: "status",
            render: (status: OrderStatus, record) => (
              <Space>
                <Tag color={statusColor(status)}>{ORDER_STATUS_LABELS[status] ?? status}</Tag>
                {record.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
                {record.urgency === "urgent" ? <Tag color="magenta">Срочный</Tag> : null}
              </Space>
            ),
          },
          {
            title: "Клиент",
            dataIndex: "client_name",
          },
          {
            title: "Оборудование",
            dataIndex: "device_label",
          },
          {
            title: "Мастер",
            dataIndex: "technician_name",
            render: (name: string | null) => name || "—",
          },
          {
            title: "Принят",
            dataIndex: "accepted_at",
            sorter: true,
            render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
          },
          {
            title: "Срок",
            dataIndex: "promised_at",
            sorter: true,
            render: (v: string | null, record) => {
              if (!v) {
                return "—";
              }
              return (
                <Typography.Text type={record.is_overdue ? "danger" : undefined}>
                  {dayjs(v).format("DD.MM.YYYY HH:mm")}
                </Typography.Text>
              );
            },
          },
          {
            title: "Срочность",
            dataIndex: "urgency",
            render: (urgency: OrderUrgency) => ORDER_URGENCY_LABELS[urgency] ?? urgency,
          },
          {
            title: "Сумма",
            dataIndex: "total",
            render: (total: string) => formatMoney(total),
          },
        ]}
      />
    </Space>
  );
}
