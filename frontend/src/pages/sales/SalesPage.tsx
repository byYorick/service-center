import { Button, Input, Select, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined } from "@ant-design/icons";
import Decimal from "decimal.js";
import dayjs from "dayjs";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateSale, useSales } from "@/api/hooks/useSales";
import { useUsers } from "@/api/hooks/useUsers";
import type { SaleListItem, SaleStatus } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { SALE_STATUS_LABELS, SALE_STATUS_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_ADD_SALE, PERM_VIEW_COST } from "@/shared/permissions";

const FILTER_KEYS = ["client", "created_by", "status", "date_from", "date_to"];

function statusColor(status: SaleStatus): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

/** Сумма серверных денежных полей без пересчёта маржи (CS-28). */
function sumServerMoney(values: (string | null | undefined)[]): string {
  let total = new Decimal(0);
  for (const value of values) {
    if (value == null || value === "") {
      continue;
    }
    try {
      total = total.plus(value);
    } catch {
      // пропускаем битые строки
    }
  }
  return total.toFixed(2);
}

export function SalesPage() {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const createSale = useCreateSale();
  const usersQuery = useUsers();

  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useSales(apiParams);
  const rows = listQuery.data?.results ?? [];

  const periodTotal = sumServerMoney(rows.map((row) => row.total));
  const periodMargin = canViewCost ? sumServerMoney(rows.map((row) => row.margin)) : null;

  const onCreate = async () => {
    try {
      const sale = await createSale.mutateAsync({});
      notification.success({ message: "Черновик продажи создан" });
      navigate(`/sales/${sale.id}`);
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось создать продажу"),
      });
    }
  };

  const columns: ColumnsType<SaleListItem> = [
    {
      title: "№",
      dataIndex: "number",
      key: "number",
      sorter: true,
      render: (v: string, row) => <Link to={`/sales/${row.id}`}>{v}</Link>,
    },
    {
      title: "Дата",
      dataIndex: "date",
      key: "date",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Клиент",
      dataIndex: "client_name",
      key: "client_name",
      render: (v: string | null) => v || "Розница",
    },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      render: (v: SaleStatus) => <Tag color={statusColor(v)}>{SALE_STATUS_LABELS[v] ?? v}</Tag>,
    },
    {
      title: "Позиций",
      dataIndex: "items_count",
      key: "items_count",
      width: 100,
    },
    {
      title: "Итого",
      dataIndex: "total",
      key: "total",
      render: (v: string) => formatMoney(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Маржа",
            dataIndex: "margin",
            key: "margin",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<SaleListItem>[number],
        ]
      : []),
    {
      title: "Сотрудник",
      dataIndex: "created_by_name",
      key: "created_by_name",
      ellipsis: true,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Продажи
        </Typography.Title>
        <RoleGate permission={PERM_ADD_SALE}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            loading={createSale.isPending}
            onClick={() => void onCreate()}
          >
            Новая продажа
          </Button>
        </RoleGate>
      </Space>

      <DataTable<SaleListItem>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={listQuery.isFetching}
        error={listQuery.error}
        total={listQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Нет продаж"
        emptyDescription="Измените фильтры или оформите продажу за прилавком"
        onRow={(row) => ({
          onClick: () => navigate(`/sales/${row.id}`),
          style: { cursor: "pointer" },
        })}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Номер, клиент, телефон"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 280 }}
            />
            <div style={{ width: 220 }}>
              <EntitySelect
                entity="client"
                value={params.filters.client ? Number(params.filters.client) : null}
                onChange={(v) => setFilter("client", v != null ? String(v) : null)}
                placeholder="Клиент"
              />
            </div>
            <Select
              allowClear
              placeholder="Сотрудник"
              style={{ width: 200 }}
              value={params.filters.created_by}
              options={(usersQuery.data?.results ?? []).map((user) => ({
                value: String(user.id),
                label: user.full_name || user.username,
              }))}
              onChange={(v) => setFilter("created_by", v ?? null)}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              value={params.filters.status}
              options={SALE_STATUS_OPTIONS}
              onChange={(v) => setFilter("status", v ?? null)}
            />
            <Input
              type="date"
              style={{ width: 160 }}
              value={params.filters.date_from ?? ""}
              onChange={(e) => setFilter("date_from", e.target.value || null)}
              aria-label="Дата с"
              title="Дата с"
            />
            <Input
              type="date"
              style={{ width: 160 }}
              value={params.filters.date_to ?? ""}
              onChange={(e) => setFilter("date_to", e.target.value || null)}
              aria-label="Дата по"
              title="Дата по"
            />
          </Space>
        }
      />

      {rows.length > 0 ? (
        <Space wrap size="large">
          <Typography.Text>
            Итого на странице: <Typography.Text strong>{formatMoney(periodTotal)}</Typography.Text>
          </Typography.Text>
          {periodMargin != null ? (
            <Typography.Text>
              Маржа на странице:{" "}
              <Typography.Text strong>{formatMoney(periodMargin)}</Typography.Text>
            </Typography.Text>
          ) : null}
          <Typography.Text type="secondary">
            Суммы и маржа — с сервера, без пересчёта в браузере.
          </Typography.Text>
        </Space>
      ) : null}
    </Space>
  );
}
