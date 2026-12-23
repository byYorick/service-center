import { Button, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import { getApiErrorDetail } from "@/api/errors";
import {
  useSaveStorageLocation,
  useStorageLocations,
  type StorageLocation,
  type StorageLocationWrite,
} from "@/api/hooks/useStorageLocations";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";
import { canOperateWarehouse } from "@/shared/permissions";
import { StorageLocationSelect } from "./StorageLocationSelect";
import { LOCATION_CONTAINER_KINDS, LOCATION_NAMES } from "./storageLocationLabels";

const FILTER_KEYS = ["warehouse", "kind"];
const locationTypes: StorageLocationWrite["kind"][] = ["cabinet", "shelf", "bin", "cell"];

function LocationForm({ onClose }: { onClose: () => void }) {
  const [form] = Form.useForm<StorageLocationWrite>();
  const warehouse = Form.useWatch("warehouse", form);
  const kind = Form.useWatch("kind", form);
  const parents = kind ? LOCATION_CONTAINER_KINDS.slice(0, locationTypes.indexOf(kind)) : [];
  const save = useSaveStorageLocation();
  return (
    <Modal
      open
      title="Новое место хранения"
      onCancel={onClose}
      okText="Создать"
      cancelText="Отмена"
      onOk={() => form.submit()}
      confirmLoading={save.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ kind: "cell" }}
        onFinish={async (data) => {
          try {
            await save.mutateAsync(data);
            onClose();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось создать адрес") });
          }
        }}
      >
        <Form.Item name="warehouse" label="Склад" rules={[{ required: true }]}>
          <EntitySelect
            entity="warehouse"
            onChange={() => form.setFieldValue("parent", undefined)}
          />
        </Form.Item>
        <Form.Item name="kind" label="Тип адреса" rules={[{ required: true }]}>
          <Select
            onChange={() => form.setFieldValue("parent", undefined)}
            options={locationTypes.map((value) => ({ value, label: LOCATION_NAMES[value] }))}
          />
        </Form.Item>
        {warehouse && parents.length > 0 && (
          <Form.Item name="parent" label="Родительский адрес">
            <StorageLocationSelect
              warehouse={warehouse}
              allowedKinds={parents}
              placeholder="Корень склада"
            />
          </Form.Item>
        )}
        <Form.Item
          name="code"
          label="Код места хранения"
          extra="Например, A-02-15. Штрихкод создаётся автоматически."
          rules={[
            { required: true },
            {
              pattern: /^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$/,
              message: "Используйте латинские буквы, цифры, точку, дефис или подчёркивание",
            },
          ]}
        >
          <Input maxLength={40} />
        </Form.Item>
        <Form.Item name="name" label="Наименование" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={120} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function StorageLocationsPage() {
  const { role, permissions } = useAuth();
  const [create, setCreate] = useState(false);
  const { params, apiParams, setFilter, setPage, setSearch, setOrdering } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const list = useStorageLocations(apiParams);
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Места хранения
        </Typography.Title>
        <Link to="/stock">К остаткам</Link>
        {canOperateWarehouse(role, permissions) && (
          <Button type="primary" onClick={() => setCreate(true)}>
            Добавить адрес
          </Button>
        )}
      </Space>
      <DataTable<StorageLocation>
        rowKey="id"
        dataSource={list.data?.results}
        loading={list.isFetching}
        error={list.error}
        total={list.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Код, наименование или штрихкод"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 295 }}
            />
            <EntitySelect
              entity="warehouse"
              placeholder="Все склады"
              value={params.filters.warehouse ? Number(params.filters.warehouse) : undefined}
              onChange={(id) => setFilter("warehouse", id ? String(id) : null)}
            />
            <Select
              allowClear
              placeholder="Все типы"
              style={{ minWidth: 150 }}
              value={params.filters.kind}
              options={Object.entries(LOCATION_NAMES).map(([value, label]) => ({ value, label }))}
              onChange={(value) => setFilter("kind", value)}
            />
          </Space>
        }
        columns={[
          {
            title: "Код",
            render: (_, row) => <Link to={`/stock/locations/${row.id}`}>{row.code}</Link>,
          },
          { title: "Наименование", dataIndex: "name" },
          { title: "Склад", dataIndex: "warehouse_name" },
          {
            title: "Родитель",
            render: (_, row) =>
              row.parent ? (
                <Link to={`/stock/locations/${row.parent}`}>{row.parent_code}</Link>
              ) : (
                "—"
              ),
          },
          {
            title: "Тип",
            render: (_, row) => (
              <Tag color={row.kind === "quarantine" ? "warning" : undefined}>
                {LOCATION_NAMES[row.kind]}
              </Tag>
            ),
          },
          { title: "Штрихкод", dataIndex: "barcode" },
        ]}
      />
      {create && <LocationForm onClose={() => setCreate(false)} />}
    </Space>
  );
}
