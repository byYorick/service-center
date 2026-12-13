import { Button, Input, Select, Space, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { Link, useNavigate } from "react-router-dom";
import { usePurchases } from "@/api/hooks/usePurchases";
import type { PurchaseListItem, PurchaseStatus } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { PURCHASE_STATUS_LABELS, PURCHASE_STATUS_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_ADD_PURCHASE, PERM_VIEW_COST } from "@/shared/permissions";
import { useAuth } from "@/auth/useAuth";

const FILTER_KEYS = ["supplier", "status", "date_from", "date_to"];

function statusColor(status: PurchaseStatus): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

export function PurchasesPage() {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = usePurchases(apiParams);

  const columns: ColumnsType<PurchaseListItem> = [
    {
      title: "№",
      dataIndex: "id",
      key: "id",
      sorter: true,
      render: (v: number) => <Link to={`/purchases/${v}`}>{v}</Link>,
    },
    {
      title: "Дата",
      dataIndex: "date",
      key: "date",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Поставщик",
      dataIndex: "supplier_name",
      key: "supplier_name",
    },
    {
      title: "Документ поставщика",
      dataIndex: "document_number",
      key: "document_number",
      ellipsis: true,
    },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      render: (v: PurchaseStatus) => (
        <Tag color={statusColor(v)}>{PURCHASE_STATUS_LABELS[v] ?? v}</Tag>
      ),
    },
    {
      title: "Позиций",
      dataIndex: "items_count",
      key: "items_count",
      width: 100,
    },
    ...(canViewCost
      ? [
          {
            title: "Сумма",
            dataIndex: "total",
            key: "total",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<PurchaseListItem>[number],
        ]
      : []),
    {
      title: "Автор",
      dataIndex: "created_by_name",
      key: "created_by_name",
      ellipsis: true,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Закупки
        </Typography.Title>
        <RoleGate permission={PERM_ADD_PURCHASE}>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => navigate("/purchases/new")}>
            Новая закупка
          </Button>
        </RoleGate>
      </Space>

      <DataTable<PurchaseListItem>
        rowKey="id"
        columns={columns}
        dataSource={listQuery.data?.results}
        loading={listQuery.isFetching}
        error={listQuery.error}
        total={listQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Нет закупок"
        emptyDescription="Измените фильтры или создайте черновик"
        onRow={(row) => ({
          onClick: () => navigate(`/purchases/${row.id}`),
          style: { cursor: "pointer" },
        })}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Номер документа, поставщик"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 280 }}
            />
            <div style={{ width: 220 }}>
              <EntitySelect
                entity="supplier"
                value={params.filters.supplier ? Number(params.filters.supplier) : null}
                onChange={(v) => setFilter("supplier", v != null ? String(v) : null)}
                placeholder="Поставщик"
              />
            </div>
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              value={params.filters.status}
              options={PURCHASE_STATUS_OPTIONS}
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

      {canViewCost && listQuery.data?.period_total != null ? (
        <Typography.Text>
          Итого по фильтрам{" "}
          <Typography.Text strong>{formatMoney(listQuery.data.period_total)}</Typography.Text>
        </Typography.Text>
      ) : null}
    </Space>
  );
}
