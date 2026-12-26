import { Table } from "@/components/AdaptiveTable";
import { useState } from "react";
import { Button, Input, Select, Space, Switch, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Link } from "react-router-dom";
import { usePartLots, useStock } from "@/api/hooks/useStock";
import { useWarehouses } from "@/api/hooks/useWarehouses";
import { EntitySelect } from "@/components/EntitySelect";
import type { LotCondition, PartLot, StockListResponse, StockRow } from "@/api/types";

/** stock_value есть в ответе API (кастомная пагинация), но не в OpenAPI. */
function stockValueOf(data: StockListResponse | undefined): string | null | undefined {
  if (!data || !("stock_value" in data)) {
    return undefined;
  }
  return (data as StockListResponse & { stock_value?: string | null }).stock_value;
}
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { useAuth } from "@/auth/useAuth";
import { LOT_CONDITION_LABELS, LOT_CONDITION_OPTIONS, OWNER_SERVICE_FILTER } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { canOperateWarehouse, PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { StorageLocationSelect } from "./StorageLocationSelect";

const FILTER_KEYS = [
  "part",
  "warehouse",
  "location",
  "owner",
  "condition",
  "category",
  "only_below_min",
  "only_below_available_min",
];

function PartLotsExpand({
  partId,
  warehouse,
  location,
  owner,
  condition,
  canViewCost,
}: {
  partId: number;
  warehouse?: string;
  location?: string;
  owner?: string;
  condition?: string;
  canViewCost: boolean;
}) {
  const [page, setPage] = useState(1);
  const lotsQuery = usePartLots(partId, {
    page,
    warehouse,
    location,
    owner,
    condition,
    only_positive: true,
    page_size: 25,
  });

  const columns: ColumnsType<PartLot> = [
    {
      title: "Штрихкод",
      dataIndex: "barcode",
      key: "barcode",
      render: (v: string, row) => <Link to={`/stock/lots/${row.id}`}>{v || `#${row.id}`}</Link>,
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Остаток",
      dataIndex: "balance",
      key: "balance",
      render: (v: string) => formatQuantity(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<PartLot>[number],
        ]
      : []),
    {
      title: "Размещение",
      key: "placements",
      render: (_: unknown, row: PartLot) =>
        row.placements
          .map((p) => {
            const ownerLabel = p.owner_name ?? "сервис";
            return `${p.warehouse_name} · ${formatQuantity(p.quantity)} (${ownerLabel})`;
          })
          .join("; ") || "—",
    },
  ];

  return (
    <Table<PartLot>
      size="small"
      rowKey="id"
      loading={lotsQuery.isFetching}
      columns={columns}
      dataSource={lotsQuery.data?.results}
      pagination={{
        current: page,
        pageSize: 25,
        total: lotsQuery.data?.count,
        showSizeChanger: false,
        onChange: setPage,
        hideOnSinglePage: true,
      }}
      locale={{ emptyText: "Нет партий" }}
    />
  );
}

export function StockPage() {
  const { hasPermission, role, permissions } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canOperate = canOperateWarehouse(role, permissions);

  const { params, apiParams, setPage, setOrdering, setSearch, setFilter, patchParams } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });

  const [filtersOpen, setFiltersOpen] = useState(false);
  const filterCount = Object.keys(params.filters).filter(
    (key) => key !== "only_below_available_min",
  ).length;
  const [detailed, setDetailed] = useState(false);
  const stockQuery = useStock(apiParams);
  const warehousesQuery = useWarehouses({ page_size: 200, is_active: true });

  const columns: ColumnsType<StockRow> = [
    {
      title: "Артикул",
      width: 120,
      render: (article: string) => (
        <Link title="Найти в номенклатуре" to={"/parts?search=" + encodeURIComponent(article)}>
          {article}
        </Link>
      ),
      dataIndex: "article",
      key: "article",
      sorter: true,
    },
    { title: "Наименование", dataIndex: "name", key: "name", sorter: true },
    {
      title: "Свободно своё",
      dataIndex: "available_quantity",
      key: "available_quantity",
      render: (v: string, row) => (
        <Typography.Text strong type={row.below_available_min ? "warning" : undefined}>
          {formatQuantity(v)} {row.unit}
        </Typography.Text>
      ),
    },
    {
      title: "В резерве",
      dataIndex: "reserved_quantity",
      render: (v: string) => formatQuantity(v),
    },

    {
      title: "Физически",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Выдано",
      dataIndex: "issued_quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Карантин",
      dataIndex: "quarantine_quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Мин.",
      dataIndex: "min_stock",
      key: "min_stock",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Дефицит",
      dataIndex: "available_deficit",
      key: "available_deficit",
      render: (v: string | null, row) =>
        v == null ? (
          "—"
        ) : (
          <Typography.Text type={row.below_available_min ? "danger" : undefined}>
            {formatQuantity(v)}
          </Typography.Text>
        ),
    },
    {
      title: "Давальческие",
      dataIndex: "consignment_quantity",
      key: "consignment_quantity",
      render: (v: string) => formatQuantity(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Ср. себестоимость",
            dataIndex: "unit_cost_avg",
            key: "unit_cost_avg",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<StockRow>[number],
        ]
      : []),
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Остатки
        </Typography.Title>
        <Space wrap>
          <Button aria-pressed={detailed} onClick={() => setDetailed(!detailed)}>
            {detailed ? "Кратко" : "Все показатели"}
          </Button>
          <Link to="/stock/locations">Места хранения</Link>
          <Link to="/stock/locations?kind=quarantine">Карантин</Link>
          {canOperate && (
            <Space wrap>
              <Link to="/stock/openings">Ввод остатков</Link>
              <Link to="/stock/transfers">Перемещение</Link>
              <Link to="/stock/write-offs">Списание</Link>
              <Link to="/stock/inventories">Инвентаризации</Link>
            </Space>
          )}
        </Space>
      </Space>

      {canViewCost && stockValueOf(stockQuery.data) != null ? (
        <Typography.Text>
          Стоимость запаса сервиса: <strong>{formatMoney(stockValueOf(stockQuery.data)!)}</strong>
        </Typography.Text>
      ) : null}

      <DataTable<StockRow>
        rowKey="part"
        columns={
          detailed
            ? columns
            : columns.filter((col) =>
                [
                  "article",
                  "name",
                  "available_quantity",
                  "reserved_quantity",
                  "quantity",
                  "available_deficit",
                ].includes(String("dataIndex" in col ? col.dataIndex : "")),
              )
        }
        dataSource={stockQuery.data?.results}
        loading={stockQuery.isFetching}
        error={stockQuery.error}
        total={stockQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Нет остатков"
        rowClassName={(row) => (row.below_available_min ? "stock-row-below-min" : "")}
        expandable={{
          expandedRowRender: (row) => (
            <PartLotsExpand
              key={JSON.stringify(params.filters)}
              partId={row.part}
              warehouse={params.filters.warehouse}
              location={params.filters.location}
              owner={params.filters.owner}
              condition={params.filters.condition}
              canViewCost={canViewCost}
            />
          ),
        }}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              key={params.search}
              placeholder="Артикул или название"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 220 }}
            />
            <Space>
              <Switch
                aria-label="Свободно ниже минимума"
                checked={params.filters.only_below_available_min === "true"}
                onChange={(checked) =>
                  patchParams({
                    page: 1,
                    filters: {
                      only_below_available_min: checked ? "true" : null,
                      ...(checked ? { owner: null } : {}),
                    },
                  })
                }
              />
              <Typography.Text>Дефицит</Typography.Text>
            </Space>
            <Button aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>
              Фильтры{filterCount ? " (" + filterCount + ")" : ""}
            </Button>
            {filtersOpen && (
              <>
                <Select
                  allowClear
                  placeholder="Склад"
                  style={{ width: 220 }}
                  value={params.filters.warehouse ? Number(params.filters.warehouse) : undefined}
                  options={(warehousesQuery.data?.results ?? []).map((w) => ({
                    value: w.id,
                    label: w.name,
                  }))}
                  onChange={(v) =>
                    patchParams({
                      page: 1,
                      filters: { warehouse: v != null ? String(v) : null, location: null },
                    })
                  }
                />
                <StorageLocationSelect
                  label="Место хранения"
                  allowedKinds={["cell", "unplaced", "quarantine", "repair"]}
                  warehouse={
                    params.filters.warehouse ? Number(params.filters.warehouse) : undefined
                  }
                  placeholder="Все места хранения"
                  value={params.filters.location ? Number(params.filters.location) : undefined}
                  onChange={(v) => setFilter("location", v != null ? String(v) : null)}
                />
                <Select
                  allowClear
                  placeholder="Владелец: все"
                  style={{ width: 140 }}
                  value={
                    params.filters.owner === OWNER_SERVICE_FILTER ? OWNER_SERVICE_FILTER : undefined
                  }
                  options={[{ value: OWNER_SERVICE_FILTER, label: "Сервис" }]}
                  onChange={(v) => {
                    if (v === OWNER_SERVICE_FILTER) {
                      setFilter("owner", OWNER_SERVICE_FILTER);
                    } else if (
                      !params.filters.owner ||
                      params.filters.owner === OWNER_SERVICE_FILTER
                    ) {
                      setFilter("owner", null);
                    }
                  }}
                />
                <div style={{ width: 220 }}>
                  <EntitySelect
                    entity="client"
                    placeholder="Клиент-владелец"
                    disabled={
                      params.filters.owner === OWNER_SERVICE_FILTER ||
                      params.filters.only_below_available_min === "true"
                    }
                    value={
                      params.filters.owner && params.filters.owner !== OWNER_SERVICE_FILTER
                        ? Number(params.filters.owner)
                        : null
                    }
                    onChange={(id) => setFilter("owner", id != null ? String(id) : null)}
                  />
                </div>
                <Select
                  allowClear
                  placeholder="Состояние"
                  style={{ width: 160 }}
                  value={params.filters.condition}
                  options={LOT_CONDITION_OPTIONS}
                  onChange={(v) => setFilter("condition", v ?? null)}
                />
              </>
            )}
            {(params.search || Object.keys(params.filters).length > 0) && (
              <Link to="/stock">Сбросить</Link>
            )}
          </Space>
        }
      />
    </Space>
  );
}
