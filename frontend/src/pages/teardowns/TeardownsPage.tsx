import { Button, Input, Select, Space, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { Link, useNavigate } from "react-router-dom";
import { useTeardowns, type TeardownListItem, type TeardownStatus } from "@/api/hooks/useTeardowns";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST } from "@/shared/permissions";

/** Контракт 11; точные codename — data-миграция API. */
const PERM_ADD_TEARDOWN = "trade.add_teardown";

const TEARDOWN_STATUS_LABELS: Record<TeardownStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
  voided: "Отменена",
};

const TEARDOWN_STATUS_OPTIONS = [
  { value: "draft" as const, label: "Черновик" },
  { value: "posted" as const, label: "Проведена" },
  { value: "voided" as const, label: "Отменена" },
];

const FILTER_KEYS = ["status", "date_from", "date_to"];

function statusColor(status: TeardownStatus): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

export function TeardownsPage() {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useTeardowns(apiParams);

  const columns: ColumnsType<TeardownListItem> = [
    {
      title: "№",
      dataIndex: "id",
      key: "id",
      sorter: true,
      render: (v: number) => <Link to={`/teardowns/${v}`}>{v}</Link>,
    },
    {
      title: "Дата",
      dataIndex: "date",
      key: "date",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Донор",
      dataIndex: "source_label",
      key: "source_label",
      ellipsis: true,
    },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      render: (v: TeardownStatus) => (
        <Tag color={statusColor(v)}>{TEARDOWN_STATUS_LABELS[v] ?? v}</Tag>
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
            title: "Себестоимость донора",
            dataIndex: "source_cost",
            key: "source_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<TeardownListItem>[number],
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
          Разборки
        </Typography.Title>
        <RoleGate permission={PERM_ADD_TEARDOWN}>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => navigate("/teardowns/new")}>
            Новая разборка
          </Button>
        </RoleGate>
      </Space>

      <DataTable<TeardownListItem>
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
        emptyText="Нет разборок"
        emptyDescription="Измените фильтры или создайте черновик"
        onRow={(row) => ({
          onClick: () => navigate(`/teardowns/${row.id}`),
          style: { cursor: "pointer" },
        })}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Донор, артикул, номер"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 280 }}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              value={params.filters.status}
              options={TEARDOWN_STATUS_OPTIONS}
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
    </Space>
  );
}
