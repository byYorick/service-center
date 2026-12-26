import { useRestoreOrders } from "./useRestoreOrders";
import { OrderLink } from "./OrderLink";
import { useState } from "react";
import { FilterOutlined, PlusOutlined } from "@ant-design/icons";
import { Button, Grid, Input, Segmented, Select, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useOrderBoard, useOrders, useTechnicians } from "@/api/hooks/useOrders";
import type { OrderListItem, OrderStatus } from "@/api/types";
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
import { Timing } from "./Review";
const FILTER_KEYS = [
  "focus",
  "issued_from",
  "issued_to",
  "accepted_from",
  "accepted_to",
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

function StatusTags({ record }: { record: OrderListItem }) {
  return (
    <Space wrap size={4}>
      <Tag color={statusColor(record.status)}>
        {ORDER_STATUS_LABELS[record.status] ?? record.status}
      </Tag>
      <Timing value={record.timing} />
      {record.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
      {record.urgency === "urgent" ? <Tag color="magenta">Срочный</Tag> : null}
    </Space>
  );
}

function CompactOrder({ record }: { record: OrderListItem }) {
  return (
    <div className="compact-order">
      <div className="repair-between">
        <OrderLink to={`/orders/${record.id}`}>{record.number}</OrderLink>
        <StatusTags record={record} />
      </div>
      <strong>
        {[record.device_label, record.equipment_revision_code].filter(Boolean).join(" · ")}
      </strong>
      <span>{record.client_name}</span>
      <span className="repair-empty">
        {record.technician_name || "Мастер не назначен"} · Принят{" "}
        {dayjs(record.accepted_at).format("DD.MM.YYYY HH:mm")}
      </span>
      {record.promised_at && (
        <Typography.Text type={record.is_overdue ? "danger" : undefined}>
          Срок {dayjs(record.promised_at).format("DD.MM.YYYY HH:mm")}
        </Typography.Text>
      )}
      <div className="repair-between">
        <span>Итого {formatMoney(record.total)}</span>
        {isPositiveMoney(record.debt) && (
          <Typography.Text type="danger">Долг {formatMoney(record.debt)}</Typography.Text>
        )}
      </div>
    </div>
  );
}
export function OrdersPage() {
  const compact = !Grid.useBreakpoint().lg;
  const { role, me } = useAuth();
  const isTechnician = role === "technician";
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") === "board" ? "board" : "table";

  const { params, apiParams, setPage, setOrdering, setSearch, setFilter, resetFilters } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });

  const listParams = isTechnician ? { ...apiParams, technician: me?.id } : apiParams;
  const boardParams = {
    focus: listParams.focus,
    issued_from: listParams.issued_from,
    issued_to: listParams.issued_to,
    accepted_from: listParams.accepted_from,
    accepted_to: listParams.accepted_to,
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

  const extraCount = [
    "status_group",
    "technician",
    "client",
    "overdue",
    "urgency",
    "issued_with_debt",
  ].filter((key) => params.filters[key]).length;
  const [more, setMore] = useState(false);
  const filtersToolbar = (
    <div className="order-filters">
      <Space wrap>
        {Object.entries(HISTORY_FILTERS).map(
          ([field, label]) =>
            params.filters[field] && (
              <Tag key={field} closable onClose={() => setFilter(field, null)}>
                {label}
              </Tag>
            ),
        )}
        {(["accepted_from", "accepted_to", "issued_from", "issued_to"] as const).map(
          (field) =>
            params.filters[field] && (
              <Tag key={field} closable onClose={() => setFilter(field, null)}>
                {field === "issued_from"
                  ? "Выдан с"
                  : field === "accepted_from"
                    ? "Принят с"
                    : "По"}{" "}
                {dayjs(params.filters[field]).format("DD.MM.YYYY")}
              </Tag>
            ),
        )}
        {(params.search || Object.keys(params.filters).length > 0) && (
          <Button onClick={resetFilters}>Сбросить</Button>
        )}
        <Input.Search
          key={params.search}
          allowClear
          aria-label="Поиск заказов"
          data-scan-target="search"
          placeholder="Номер, код этикетки, S/N или симптом"
          defaultValue={params.search}
          onSearch={setSearch}
          style={{ width: "min(330px,100%)" }}
        />
        <Select
          allowClear
          placeholder="Статус"
          style={{ width: 200 }}
          value={params.filters.status}
          options={ORDER_STATUS_OPTIONS}
          onChange={(value) => setFilter("status", value)}
        />
        <Button icon={<FilterOutlined />} aria-expanded={more} onClick={() => setMore(!more)}>
          Фильтры{extraCount ? " (" + extraCount + ")" : ""}
        </Button>
      </Space>
      {more && (
        <Space wrap>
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
            placeholder="Требует внимания"
            style={{ width: 215 }}
            value={params.filters.focus}
            options={[
              { value: "stage", label: "Задержка этапа" },
              { value: "today", label: "Сегодня" },
              { value: "call", label: "Перезвонить сегодня" },
              { value: "waiting", label: "Нет ответа" },
              { value: "supply", label: "Просрочена поставка" },
            ]}
            onChange={(v) => setFilter("focus", v)}
          />
          <Select
            allowClear
            placeholder="Срочность"
            style={{ width: 155 }}
            value={params.filters.urgency}
            options={Object.entries(ORDER_URGENCY_LABELS).map(([value, label]) => ({
              value,
              label,
            }))}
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
      )}
    </div>
  );

  return (
    <div className="repair-page">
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

      <div className="repair-box order-catalog">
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
            onRow={(record) => ({
              onClick: (event) => {
                if (
                  (event.target as HTMLElement).closest(
                    "a,button,input,label,select,textarea,[role=button]",
                  )
                )
                  return;
                void navigate(`/orders/${record.id}`, {
                  state: {
                    from: location.pathname + location.search,
                    top: window.scrollY,
                  },
                });
              },
              style: { cursor: "pointer" },
            })}
            toolbar={filtersToolbar}
            columns={
              compact
                ? [
                    {
                      title: "Заказ",
                      dataIndex: "number",
                      sorter: true,
                      render: (_, record) => <CompactOrder record={record} />,
                    },
                  ]
                : [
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
                      render: (_, record) => <StatusTags record={record} />,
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
                  ]
            }
          />
        )}
      </div>
    </div>
  );
}
