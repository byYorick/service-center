import { Button, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateInventory, useInventories } from "@/api/hooks/useInventories";
import { useWarehouses } from "@/api/hooks/useWarehouses";
import type { Inventory, InventoryStatus, InventoryWrite } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import { INVENTORY_STATUS_LABELS, INVENTORY_STATUS_OPTIONS } from "@/shared/labels";

const FILTER_KEYS = ["warehouse", "status"];

export function InventoriesPage() {
  const navigate = useNavigate();
  const { params, apiParams, setPage, setOrdering, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useInventories(apiParams);
  const warehousesQuery = useWarehouses({ page_size: 200, is_active: true });
  const createInventory = useCreateInventory();

  const [createOpen, setCreateOpen] = useState(false);
  const [form] = Form.useForm<InventoryWrite>();

  const columns: ColumnsType<Inventory> = [
    {
      title: "№",
      dataIndex: "id",
      key: "id",
      sorter: true,
      render: (v: number) => <Link to={`/stock/inventories/${v}`}>{v}</Link>,
    },
    {
      title: "Склад",
      dataIndex: "warehouse_name",
      key: "warehouse_name",
    },
    {
      title: "Дата",
      dataIndex: "date",
      key: "date",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      render: (v: InventoryStatus) => (
        <Tag color={v === "posted" ? "success" : "processing"}>
          {INVENTORY_STATUS_LABELS[v] ?? v}
        </Tag>
      ),
    },
    {
      title: "Комментарий",
      dataIndex: "comment",
      key: "comment",
      ellipsis: true,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Инвентаризации
        </Typography.Title>
        <Space>
          <Link to="/stock">← К остаткам</Link>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            Создать
          </Button>
        </Space>
      </Space>

      <DataTable<Inventory>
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
        emptyText="Нет инвентаризаций"
        onRow={(row) => ({
          onClick: () => navigate(`/stock/inventories/${row.id}`),
          style: { cursor: "pointer" },
        })}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Select
              allowClear
              placeholder="Склад"
              style={{ width: 220 }}
              value={params.filters.warehouse ? Number(params.filters.warehouse) : undefined}
              options={(warehousesQuery.data?.results ?? []).map((w) => ({
                value: w.id,
                label: w.name,
              }))}
              onChange={(v) => setFilter("warehouse", v != null ? String(v) : null)}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              value={params.filters.status}
              options={INVENTORY_STATUS_OPTIONS}
              onChange={(v) => setFilter("status", v ?? null)}
            />
          </Space>
        }
      />

      <Modal
        title="Новая инвентаризация"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false);
          form.resetFields();
        }}
        onOk={() => form.submit()}
        confirmLoading={createInventory.isPending}
        destroyOnHidden
        okText="Создать"
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={async (values) => {
            try {
              const created = await createInventory.mutateAsync(values);
              notification.success({ message: "Черновик создан" });
              setCreateOpen(false);
              form.resetFields();
              navigate(`/stock/inventories/${created.id}`);
            } catch (error) {
              if (!applyApiFieldErrors(form, error)) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось создать"),
                });
              }
            }
          }}
        >
          <Form.Item
            name="warehouse"
            label="Склад"
            rules={[{ required: true, message: "Укажите склад" }]}
          >
            <EntitySelect entity="warehouse" />
          </Form.Item>
          <Form.Item name="date" label="Дата">
            <Input type="date" />
          </Form.Item>
          <Form.Item name="comment" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
