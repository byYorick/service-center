import { useRestoreOrders } from "./useRestoreOrders";
import { OrderLink } from "./OrderLink";
import { PlusOutlined } from "@ant-design/icons";
import { Button, Input, Segmented, Select, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link, useSearchParams } from "react-router-dom";
import { useOrderBoard, useOrders, useTechnicians } from "@/api/hooks/useOrders";
import type { OrderListItem, OrderStatus, OrderUrgency } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { ORDER_STATUS_LABELS, ORDER_STATUS_OPTIONS, ORDER_URGENCY_LABELS } from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PERM_ADD_REPAIR_ORDER } from "@/shared/permissions";
import { OrdersBoard } from "./OrdersBoard";
import { OrdersTabs } from "./OrdersTabs";

const HISTORY_FILTERS = {
  device: "История устройства",
  equipment_model: "История модели",
  equipment_revision: "История ревизии",
  board_revision: "История платы",
  fault_code: "История кода ошибки",
  diagnostic_part: "История компонента",
};
const FILTER_KEYS = [
  "status",
  "status_group",
  "urgency",
  "issued_with_debt",
  "technician",
  "client",
  "overdue",
  ...Object.keys(HISTORY_FILTERS),
];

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
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") === "board" ? "board" : "table";

  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });

  const listParams = isTechnician ? { ...apiParams, technician: me?.id } : apiParams;
  const boardParams = {
    status: listParams.status,
    urgency: listParams.urgency,
    issued_with_debt: listParams.issued_with_debt,
    status_group: listParams.status_group,
    technician: listParams.technician,
    client: listParams.client,
    device: listParams.device,
    equipment_model: listParams.equipment_model,
    equipment_revision: listParams.equipment_revision,
    board_revision: listParams.board_revision,
    fault_code: listParams.fault_code,
    diagnostic_part: listParams.diagnostic_part,
    overdue: listParams.overdue,
    search: listParams.search,
    ordering: listParams.ordering,
  };

  const listQuery = useOrders(listParams, { enabled: view === "table" });
  const boardQuery = useOrderBoard(boardParams, { enabled: view === "board" });

  useRestoreOrders(view === "board" ? boardQuery.isSuccess : listQuery.isSuccess);
  const techniciansQuery = useTechnicians({ enabled: !isTechnician });
  const technicians = techniciansQuery.data ?? [];

  const setView = (next: "table" | "board") => {
    setSearchParams(
      (prev) => {
        const nextParams = new URLSearchParams(prev);
        if (next === "board") {
          nextParams.set("view", "board");
        } else {
          nextParams.delete("view");
        }
        return nextParams;
      },
      { replace: true },
    );
  };

  const filtersToolbar = (
    <Space wrap style={{ marginBottom: 16 }}>
      {Object.entries(HISTORY_FILTERS).map(
        ([field, label]) =>
          params.filters[field] && (
            <Tag key={field} closable onClose={() => setFilter(field, null)}>
              {label}
            </Tag>
          ),
      )}
      <Input.Search
        allowClear
        placeholder="Номер, S/N, симптом, ревизия, компонент"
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
      <Select
        allowClear
        placeholder="Группа"
        style={{ width: 180 }}
        value={params.filters.status_group}
        options={[{ value: "open", label: "В работе" }]}
        onChange={(value) => setFilter("status_group", value)}
      />
      <Select
        allowClear
        placeholder="Срочность"
        style={{ width: 155 }}
        value={params.filters.urgency}
        options={Object.entries(ORDER_URGENCY_LABELS).map(([value, label]) => ({ value, label }))}
        onChange={(value) => setFilter("urgency", value)}
      />
      {role === "admin" && (
        <Select
          allowClear
          placeholder="Выдача с долгом"
          style={{ width: 190 }}
          value={params.filters.issued_with_debt}
          options={[{ value: "true", label: "Выданы с долгом" }]}
          onChange={(value) => setFilter("issued_with_debt", value)}
        />
      )}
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
          loading={techniciansQuery.isLoading}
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
  );

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <OrdersTabs />
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Заказы
        </Typography.Title>
        <Space wrap>
          <Segmented
            value={view}
            onChange={(value) => setView(value as "table" | "board")}
            options={[
              { label: "Таблица", value: "table" },
              { label: "Доска", value: "board" },
            ]}
          />
          <RoleGate permission={PERM_ADD_REPAIR_ORDER}>
            <Link to="/orders/intake">
              <Button type="primary" icon={<PlusOutlined />}>
                Принять оборудование
              </Button>
            </Link>
          </RoleGate>
        </Space>
      </Space>

      {view === "board" ? (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          {filtersToolbar}
          <OrdersBoard
            columns={boardQuery.data?.columns}
            loading={boardQuery.isLoading || boardQuery.isFetching}
            error={boardQuery.error}
            hideClosedColumns={params.filters.status_group === "open"}
          />
        </Space>
      ) : (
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
          emptyDescription="Измените фильтры или выполните приёмку"
          toolbar={filtersToolbar}
          columns={[
            {
              title: "Номер",
              dataIndex: "number",
              sorter: true,
              render: (number: string, record) => (
                <OrderLink to={`/orders/${record.id}`}>{number}</OrderLink>
              ),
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
              render: (_, row) =>
                [row.device_label, row.equipment_revision_code].filter(Boolean).join(" · "),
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
            {
              title: "Долг",
              dataIndex: "debt",
              render: (debt: string) => (
                <Typography.Text type={isPositiveMoney(debt) ? "danger" : undefined}>
                  {formatMoney(debt)}
                </Typography.Text>
              ),
            },
          ]}
        />
      )}
    </Space>
  );
}
