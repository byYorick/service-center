import { Button, Grid, Input, Select, Space, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { Link, useLocation, useNavigate } from "react-router-dom";
import "./PurchasesPage.css";
import { usePurchases } from "@/api/hooks/usePurchases";
import type { PurchaseListItem, PurchaseStatus } from "@/api/types";
import { DateRangeFilter, DataTable, useDataTableParams } from "@/components/DataTable";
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
  const compact = !Grid.useBreakpoint().lg;
  const { search } = useLocation();
  const state = { filters: search };
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter, patchParams } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });
  const listQuery = usePurchases(apiParams);

  const columns: ColumnsType<PurchaseListItem> = compact
    ? [
        {
          title: "Закупка",
          dataIndex: "date",
          sorter: true,
          render: (_, row) => (
            <div className="purchase-list-card">
              <div>
                <Link to={"/purchases/" + row.id} state={state}>
                  №{row.id} от {dayjs(row.date).format("DD.MM.YYYY")}
                </Link>
                <Tag color={statusColor(row.status)}>{PURCHASE_STATUS_LABELS[row.status]}</Tag>
              </div>
              <strong>{row.supplier_name}</strong>
              {row.document_number && <span>Документ №{row.document_number}</span>}
              <div>
                <span>Позиций · {row.items_count}</span>
                {canViewCost && row.total != null && <strong>{formatMoney(row.total)}</strong>}
              </div>
            </div>
          ),
        },
      ]
    : [
        {
          title: "№",
          dataIndex: "id",
          key: "id",
          sorter: true,
          render: (v: number) => (
            <Link state={state} to={`/purchases/${v}`}>
              {v}
            </Link>
          ),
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
          title: "Накладная",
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
          width: 88,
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
        size="middle"
        scroll={{ x: compact ? true : 820 }}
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
          onClick: (event) => {
            if (!(event.target as HTMLElement).closest("a"))
              navigate(`/purchases/${row.id}`, { state });
          },
          style: { cursor: "pointer" },
        })}
        toolbar={
          <div className="purchase-list-filters">
            <Input.Search
              allowClear
              key={params.search}
              aria-label="Поиск закупок"
              placeholder="Номер накладной, поставщик"
              defaultValue={params.search}
              onSearch={setSearch}
            />
            <div>
              <EntitySelect
                entity="supplier"
                ariaLabel="Поставщик"
                value={params.filters.supplier ? Number(params.filters.supplier) : null}
                onChange={(v) => setFilter("supplier", v != null ? String(v) : null)}
                placeholder="Поставщик"
              />
            </div>
            <Select
              allowClear
              placeholder="Статус"
              aria-label="Статус"
              value={params.filters.status}
              options={PURCHASE_STATUS_OPTIONS}
              onChange={(v) => setFilter("status", v ?? null)}
            />
            <DateRangeFilter filters={params.filters} setFilter={setFilter} />
            {params.search || Object.keys(params.filters).length || params.ordering ? (
              <Button
                onClick={() =>
                  patchParams({
                    search: null,
                    ordering: null,
                    page: 1,
                    filters: Object.fromEntries(FILTER_KEYS.map((k) => [k, null])),
                  })
                }
              >
                Сбросить
              </Button>
            ) : null}
          </div>
        }
      />

      {canViewCost && listQuery.data?.period_total != null ? (
        <Typography.Text>
          Сумма документов по фильтрам{" "}
          <Typography.Text strong>{formatMoney(listQuery.data.period_total)}</Typography.Text>
        </Typography.Text>
      ) : null}
    </Space>
  );
}
