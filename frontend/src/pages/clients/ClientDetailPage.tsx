import {
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Spin,
  Switch,
  Tabs,
  Tag,
  Typography,
  notification,
} from "antd";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClient, useUpdateClient } from "@/api/hooks/useClients";
import {
  useClientDevices,
  useCreateClientDevice,
  useDeactivateClientDevice,
  useUpdateClientDevice,
} from "@/api/hooks/useDevices";
import {
  useClientWarehouses,
  useCreateClientWarehouse,
  useDeactivateClientWarehouse,
  useUpdateClientWarehouse,
} from "@/api/hooks/useWarehouses";
import type {
  ClientKind,
  ClientWarehouseWrite,
  ClientWrite,
  Device,
  DeviceWrite,
  Warehouse,
} from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { CLIENT_KIND_LABELS, CLIENT_KIND_OPTIONS } from "@/shared/labels";
import {
  PERM_ADD_DEVICE,
  PERM_ADD_WAREHOUSE,
  PERM_CHANGE_CLIENT,
  PERM_CHANGE_DEVICE,
  PERM_CHANGE_WAREHOUSE,
  PERM_DELETE_DEVICE,
  PERM_DELETE_WAREHOUSE,
} from "@/shared/permissions";
import { ClientStockPanel } from "./ClientStockPanel";

function ClientMainTab({ clientId }: { clientId: number }) {
  const clientQuery = useClient(clientId);
  const updateClient = useUpdateClient();
  const [form] = Form.useForm<ClientWrite>();
  const kind = Form.useWatch("kind", form) as ClientKind | undefined;
  const client = clientQuery.data;

  if (clientQuery.isLoading) {
    return <Spin />;
  }
  if (clientQuery.isError || !client) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(clientQuery.error, "Не удалось загрузить клиента")}
      />
    );
  }

  return (
    <RoleGate
      permission={PERM_CHANGE_CLIENT}
      fallback={
        <Space direction="vertical">
          <Typography.Text>
            {client.kind ? CLIENT_KIND_LABELS[client.kind] : "—"} · {client.phone || "без телефона"}
          </Typography.Text>
          {client.inn ? <Typography.Text>ИНН: {client.inn}</Typography.Text> : null}
          {client.note ? <Typography.Paragraph>{client.note}</Typography.Paragraph> : null}
          <Tag color={client.is_active ? "success" : undefined}>
            {client.is_active ? "Активен" : "Неактивен"}
          </Tag>
        </Space>
      }
    >
      <Form<ClientWrite>
        form={form}
        layout="vertical"
        key={client.id}
        initialValues={{
          kind: client.kind,
          name: client.name,
          phone: client.phone,
          email: client.email,
          inn: client.inn,
          legal_address: client.legal_address,
          note: client.note,
          is_active: client.is_active,
        }}
        onFinish={async (values) => {
          try {
            await updateClient.mutateAsync({ id: client.id, ...values });
            notification.success({ message: "Клиент сохранён" });
          } catch (error) {
            applyApiFieldErrors(form, error);
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить"),
            });
          }
        }}
        style={{ maxWidth: 560 }}
      >
        <Form.Item name="kind" label="Вид" rules={[{ required: true }]}>
          <Select options={CLIENT_KIND_OPTIONS} />
        </Form.Item>
        <Form.Item
          name="name"
          label={kind === "organization" ? "Наименование" : "ФИО"}
          rules={[{ required: true, message: "Укажите название" }]}
        >
          <Input />
        </Form.Item>
        <Form.Item name="phone" label="Телефон">
          <Input />
        </Form.Item>
        <Form.Item name="email" label="Email">
          <Input />
        </Form.Item>
        {kind === "organization" ? (
          <>
            <Form.Item
              name="inn"
              label="ИНН"
              rules={[{ required: true, message: "Для организации укажите ИНН" }]}
            >
              <Input />
            </Form.Item>
            <Form.Item name="legal_address" label="Юридический адрес">
              <Input.TextArea rows={2} />
            </Form.Item>
          </>
        ) : null}
        <Form.Item name="note" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
        <Form.Item name="is_active" label="Активен" valuePropName="checked">
          <Switch />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={updateClient.isPending}>
          Сохранить
        </Button>
      </Form>
    </RoleGate>
  );
}

function WarehousesTab({ clientId }: { clientId: number }) {
  const { params, apiParams, setPage, setOrdering, setSearch } = useDataTableParams({
    prefix: "wh",
  });
  const listQuery = useClientWarehouses(clientId, apiParams);
  const createWarehouse = useCreateClientWarehouse(clientId);
  const updateWarehouse = useUpdateClientWarehouse(clientId);
  const deactivateWarehouse = useDeactivateClientWarehouse(clientId);
  const [createOpen, setCreateOpen] = useState(false);
  const [editItem, setEditItem] = useState<Warehouse | null>(null);
  const [createForm] = Form.useForm<ClientWarehouseWrite>();
  const [editForm] = Form.useForm<ClientWarehouseWrite>();

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Text type="secondary">Склады и объекты эксплуатации клиента</Typography.Text>
        <RoleGate permission={PERM_ADD_WAREHOUSE}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              createForm.setFieldsValue({ name: "", code: "", address: "", is_active: true });
              setCreateOpen(true);
            }}
          >
            Добавить склад
          </Button>
        </RoleGate>
      </Space>

      <DataTable<Warehouse>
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
        emptyText="Складов нет"
        emptyDescription="Добавьте склад или объект эксплуатации"
        toolbar={
          <Input.Search
            allowClear
            placeholder="Название или код"
            defaultValue={params.search}
            onSearch={setSearch}
            style={{ width: 280, marginBottom: 16 }}
          />
        }
        columns={[
          { title: "Название", dataIndex: "name", sorter: true },
          { title: "Код", dataIndex: "code" },
          { title: "Адрес", dataIndex: "address" },
          {
            title: "Статус",
            dataIndex: "is_active",
            render: (active: boolean) =>
              active ? <Tag color="success">Активен</Tag> : <Tag>Неактивен</Tag>,
          },
          {
            title: "",
            key: "actions",
            render: (_, record) => (
              <Space>
                <PrintLabelButton
                  template="warehouse"
                  objectId={record.id}
                  size="small"
                  type="link"
                  label="Этикетка"
                />
                <RoleGate permission={PERM_CHANGE_WAREHOUSE}>
                  <Button
                    type="link"
                    onClick={() => {
                      setEditItem(record);
                      editForm.setFieldsValue({
                        name: record.name,
                        code: record.code,
                        address: record.address,
                        is_active: record.is_active,
                      });
                    }}
                  >
                    Изменить
                  </Button>
                </RoleGate>
                {record.is_active ? (
                  <RoleGate permission={PERM_DELETE_WAREHOUSE}>
                    <Button
                      type="link"
                      danger
                      onClick={async () => {
                        try {
                          await deactivateWarehouse.mutateAsync(record.id);
                          notification.success({ message: "Склад деактивирован" });
                        } catch (error) {
                          notification.error({
                            message: getApiErrorDetail(error, "Не удалось деактивировать"),
                          });
                        }
                      }}
                    >
                      Деактивировать
                    </Button>
                  </RoleGate>
                ) : null}
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title="Новый склад клиента"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createWarehouse.isPending}
        destroyOnClose
        okText="Создать"
        cancelText="Отмена"
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await createWarehouse.mutateAsync(values);
              notification.success({ message: "Склад создан" });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(createForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать склад"),
              });
            }
          }}
        >
          <Form.Item name="name" label="Название" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="code" label="Код">
            <Input />
          </Form.Item>
          <Form.Item name="address" label="Адрес">
            <Input />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editItem ? `Склад «${editItem.name}»` : "Склад"}
        open={Boolean(editItem)}
        onCancel={() => setEditItem(null)}
        onOk={() => editForm.submit()}
        confirmLoading={updateWarehouse.isPending}
        destroyOnClose
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form
          form={editForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editItem) {
              return;
            }
            try {
              await updateWarehouse.mutateAsync({ warehouseId: editItem.id, ...values });
              notification.success({ message: "Склад обновлён" });
              setEditItem(null);
            } catch (error) {
              applyApiFieldErrors(editForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <Form.Item name="name" label="Название" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="code" label="Код">
            <Input />
          </Form.Item>
          <Form.Item name="address" label="Адрес">
            <Input />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}

function DevicesTab({ clientId }: { clientId: number }) {
  const { params, apiParams, setPage, setOrdering, setSearch } = useDataTableParams({
    prefix: "dev",
  });
  const listQuery = useClientDevices(clientId, apiParams);
  const warehousesQuery = useClientWarehouses(clientId, { page_size: 200 });
  const createDevice = useCreateClientDevice(clientId);
  const updateDevice = useUpdateClientDevice(clientId);
  const deactivateDevice = useDeactivateClientDevice(clientId);
  const [createOpen, setCreateOpen] = useState(false);
  const [editItem, setEditItem] = useState<Device | null>(null);
  const [createForm] = Form.useForm<DeviceWrite>();
  const [editForm] = Form.useForm<DeviceWrite>();

  const siteNameById = new Map(
    (warehousesQuery.data?.results ?? []).map((wh) => [wh.id, wh.name] as const),
  );

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Text type="secondary">Оборудование клиента</Typography.Text>
        <RoleGate permission={PERM_ADD_DEVICE}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              createForm.setFieldsValue({
                kind: "",
                brand: "",
                model: "",
                serial_number: "",
                site_id: null,
                note: "",
                is_active: true,
              });
              setCreateOpen(true);
            }}
          >
            Добавить оборудование
          </Button>
        </RoleGate>
      </Space>

      <DataTable<Device>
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
        emptyText="Оборудования нет"
        emptyDescription="Добавьте единицу техники"
        toolbar={
          <Input.Search
            allowClear
            placeholder="Бренд, модель, серийный номер"
            defaultValue={params.search}
            onSearch={setSearch}
            style={{ width: 320, marginBottom: 16 }}
          />
        }
        columns={[
          { title: "Тип", dataIndex: "kind", sorter: true },
          { title: "Бренд", dataIndex: "brand" },
          { title: "Модель", dataIndex: "model" },
          { title: "Серийный №", dataIndex: "serial_number", sorter: true },
          {
            title: "Объект",
            dataIndex: "site_id",
            render: (siteId: number | null) =>
              (siteId != null ? siteNameById.get(siteId) : undefined) ?? "—",
          },
          {
            title: "Статус",
            dataIndex: "is_active",
            render: (active: boolean) =>
              active ? <Tag color="success">Активен</Tag> : <Tag>Неактивен</Tag>,
          },
          {
            title: "",
            key: "actions",
            render: (_, record) => (
              <Space>
                <RoleGate permission={PERM_CHANGE_DEVICE}>
                  <Button
                    type="link"
                    onClick={() => {
                      setEditItem(record);
                      editForm.setFieldsValue({
                        kind: record.kind,
                        brand: record.brand,
                        model: record.model,
                        serial_number: record.serial_number,
                        site_id: record.site_id,
                        note: record.note,
                        is_active: record.is_active,
                      });
                    }}
                  >
                    Изменить
                  </Button>
                </RoleGate>
                {record.is_active ? (
                  <RoleGate permission={PERM_DELETE_DEVICE}>
                    <Button
                      type="link"
                      danger
                      onClick={async () => {
                        try {
                          await deactivateDevice.mutateAsync(record.id);
                          notification.success({ message: "Оборудование деактивировано" });
                        } catch (error) {
                          notification.error({
                            message: getApiErrorDetail(error, "Не удалось деактивировать"),
                          });
                        }
                      }}
                    >
                      Деактивировать
                    </Button>
                  </RoleGate>
                ) : null}
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title="Новое оборудование"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        confirmLoading={createDevice.isPending}
        destroyOnClose
        okText="Создать"
        cancelText="Отмена"
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await createDevice.mutateAsync(values);
              notification.success({ message: "Оборудование добавлено" });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(createForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить"),
              });
            }
          }}
        >
          <Form.Item name="kind" label="Тип" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="brand" label="Бренд">
            <Input />
          </Form.Item>
          <Form.Item name="model" label="Модель">
            <Input />
          </Form.Item>
          <Form.Item name="serial_number" label="Серийный номер">
            <Input />
          </Form.Item>
          <Form.Item name="site_id" label="Объект эксплуатации">
            <EntitySelect
              entity="warehouse"
              params={{ client: clientId, kind: "client" }}
              placeholder="Склад клиента"
            />
          </Form.Item>
          <Form.Item name="note" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Оборудование"
        open={Boolean(editItem)}
        onCancel={() => setEditItem(null)}
        onOk={() => editForm.submit()}
        confirmLoading={updateDevice.isPending}
        destroyOnClose
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form
          form={editForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editItem) {
              return;
            }
            try {
              await updateDevice.mutateAsync({ deviceId: editItem.id, ...values });
              notification.success({ message: "Оборудование обновлено" });
              setEditItem(null);
            } catch (error) {
              applyApiFieldErrors(editForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <Form.Item name="kind" label="Тип" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="brand" label="Бренд">
            <Input />
          </Form.Item>
          <Form.Item name="model" label="Модель">
            <Input />
          </Form.Item>
          <Form.Item name="serial_number" label="Серийный номер">
            <Input />
          </Form.Item>
          <Form.Item name="site_id" label="Объект эксплуатации">
            <EntitySelect
              entity="warehouse"
              params={{ client: clientId, kind: "client" }}
              placeholder="Склад клиента"
            />
          </Form.Item>
          <Form.Item name="note" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}

export function ClientDetailPage() {
  const { id } = useParams();
  const clientId = Number(id);
  const clientQuery = useClient(Number.isFinite(clientId) ? clientId : undefined);

  if (!Number.isFinite(clientId) || clientId <= 0) {
    return <Alert type="error" showIcon message="Некорректный идентификатор клиента" />;
  }

  const title = clientQuery.data?.name ?? `Клиент #${clientId}`;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space>
        <Link to="/clients">← К списку</Link>
      </Space>
      <Typography.Title level={3} style={{ margin: 0 }}>
        {title}
      </Typography.Title>
      <Tabs
        destroyInactiveTabPane
        items={[
          { key: "main", label: "Карточка", children: <ClientMainTab clientId={clientId} /> },
          {
            key: "warehouses",
            label: "Склады",
            children: (
              <Tabs
                destroyInactiveTabPane
                items={[
                  {
                    key: "list",
                    label: "Список складов",
                    children: <WarehousesTab clientId={clientId} />,
                  },
                  {
                    key: "stock",
                    label: "Остатки давальческих",
                    children: <ClientStockPanel clientId={clientId} />,
                  },
                ]}
              />
            ),
          },
          {
            key: "devices",
            label: "Оборудование",
            children: <DevicesTab clientId={clientId} />,
          },
        ]}
      />
    </Space>
  );
}
