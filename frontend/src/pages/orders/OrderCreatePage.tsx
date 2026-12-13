import { Button, Grid, Card, Col, Form, Input, Modal, Row, Select, Space, Typography } from "antd";
import { modal, notification } from "@/shared/feedback";
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useMemo, useState, useRef } from "react";
import { useNavigate, useBeforeUnload, useBlocker } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateClient } from "@/api/hooks/useClients";
import { useClientDevices, useCreateClientDevice } from "@/api/hooks/useDevices";
import { useCreateOrdersBulk, useTechnicians } from "@/api/hooks/useOrders";
import type {
  ClientKind,
  ClientWrite,
  DeviceWrite,
  OrderBulkCreateWrite,
  OrderUrgency,
} from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import type { EntityOption } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { ORDER_URGENCY_OPTIONS } from "@/shared/labels";
import { PERM_ADD_CLIENT, PERM_ADD_DEVICE, PERM_ADD_REPAIR_ORDER } from "@/shared/permissions";
import { ClientFormFields } from "@/pages/clients/ClientFormFields";
import { DeviceFormFields } from "@/pages/clients/DeviceFormFields";
import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";
import { OrdersTabs } from "./OrdersTabs";

type IntakeItem = {
  device?: number;
  device_location?: number | null;
  defect_declared?: string;
  completeness?: string;
  appearance?: string;
};

type OrderFormValues = {
  client: number;
  urgency: OrderUrgency;
  promised_at?: string;
  estimate?: string;
  technician?: number | null;
  items: IntakeItem[];
};

const TABLE_COLUMNS =
  "minmax(200px, 2fr) minmax(160px, 1.5fr) minmax(120px, 1fr) minmax(120px, 1fr) 40px";

/**
 * Приём оборудования: один клиент — одна или несколько позиций (массовый приём).
 */
export function OrderCreatePage() {
  const navigate = useNavigate();
  const compact = !Grid.useBreakpoint().lg;
  const submitted = useRef(false);
  const [form] = Form.useForm<OrderFormValues>();
  const [clientForm] = Form.useForm<ClientWrite>();
  const [deviceForm] = Form.useForm<DeviceWrite>();
  const [clientModalOpen, setClientModalOpen] = useState(false);
  const [deviceModalOpen, setDeviceModalOpen] = useState(false);
  const [deviceTargetIndex, setDeviceTargetIndex] = useState<number | null>(null);
  const [selectedClientOption, setSelectedClientOption] = useState<EntityOption | null>(null);

  const clientId = Form.useWatch("client", form) as number | undefined;
  const clientKind = Form.useWatch("kind", clientForm) as ClientKind | undefined;

  const dirty = () =>
    !submitted.current && (form.isFieldsTouched() || Boolean(form.getFieldValue("client")));
  const blocker = useBlocker(({ nextLocation }) => nextLocation.pathname !== "/login" && dirty());
  useBeforeUnload((event) => {
    if (dirty()) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  function changeClient(value: number | null, option?: EntityOption) {
    const items: IntakeItem[] = form.getFieldValue("items") ?? [];
    const change = () => {
      setSelectedClientOption(option ?? null);
      form.setFieldsValue({
        client: value ?? undefined,
        items: [{ defect_declared: "", completeness: "", appearance: "" }],
      });
    };
    if (
      clientId &&
      value !== clientId &&
      (items.length > 1 || items.some((item) => Object.values(item).some(Boolean)))
    ) {
      modal.confirm({
        title: "Сменить клиента?",
        content: `Заполненные строки оборудования будут удалены. Количество строк — ${items.length}.`,
        okText: "Сменить и очистить",
        cancelText: "Отмена",
        onOk: change,
      });
    } else if (clientId !== value) {
      if (!clientId) {
        setSelectedClientOption(option ?? null);
        form.setFieldValue("client", value);
      } else change();
    }
  }
  const createOrders = useCreateOrdersBulk();
  const createClient = useCreateClient();
  const createDevice = useCreateClientDevice(clientId ?? 0);
  const devicesQuery = useClientDevices(clientId, {
    page_size: 200,
    is_active: true,
  });
  const techniciansQuery = useTechnicians();
  const technicians = techniciansQuery.data ?? [];

  const deviceOptions = useMemo(
    () =>
      (devicesQuery.data?.results ?? []).map((device) => ({
        value: device.id,
        label: [
          device.kind,
          device.brand,
          device.equipment_model_name ?? device.model,
          device.equipment_revision_code,
          device.serial_number,
        ]
          .filter(Boolean)
          .join(" · "),
      })),
    [devicesQuery.data?.results],
  );

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <OrdersTabs />
      <Modal
        open={blocker.state === "blocked"}
        title="Покинуть приёмку?"
        okText="Уйти без сохранения"
        cancelText="Остаться"
        onCancel={() => blocker.reset?.()}
        onOk={() => blocker.proceed?.()}
      >
        Введённые данные будут потеряны.
      </Modal>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Приёмка
      </Typography.Title>
      <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>
        Один клиент — несколько аппаратов одной формой. Неисправность необязательна.
      </Typography.Paragraph>

      <Card size="small">
        <Form<OrderFormValues>
          form={form}
          layout="vertical"
          initialValues={{
            urgency: "normal",
            items: [{ device: undefined, defect_declared: "", completeness: "", appearance: "" }],
          }}
          onFinish={async (values) => {
            const payload: OrderBulkCreateWrite = {
              client: values.client,
              urgency: values.urgency,
              promised_at: values.promised_at ? dayjs(values.promised_at).toISOString() : null,
              estimate: values.estimate || null,
              discount: "0.00",
              diagnosis: "",
              technician: values.technician ?? null,
              items: values.items.map((item) => ({
                device: item.device as number,
                device_location: item.device_location,
                defect_declared: item.defect_declared ?? "",
                completeness: item.completeness ?? "",
                appearance: item.appearance ?? "",
              })),
            };
            try {
              const result = await createOrders.mutateAsync(payload);
              submitted.current = true;
              const created = result.items;
              if (created.length === 1) {
                notification.success({ message: `Заказ ${created[0].number} принят` });
                navigate(`/orders/${created[0].id}`, { replace: true });
                return;
              }
              notification.success({
                message: `Принято заказов: ${created.length}`,
                description: created.map((order) => order.number).join(", "),
              });
              navigate(`/orders?client=${values.client}`, { replace: true });
            } catch (error) {
              applyApiFieldErrors(form, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось принять оборудование"),
              });
            }
          }}
        >
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item label="Клиент" required style={{ marginBottom: 0 }}>
                <Space.Compact style={{ width: "100%" }}>
                  <Form.Item
                    name="client"
                    trigger="onSelectClient"
                    noStyle
                    rules={[{ required: true, message: "Выберите клиента" }]}
                  >
                    <EntitySelect
                      entity="client"
                      autoFocus
                      placeholder="Поиск по имени или телефону"
                      extraOptions={selectedClientOption ? [selectedClientOption] : undefined}
                      onChange={(value) => changeClient(value)}
                    />
                  </Form.Item>
                  <RoleGate permission={PERM_ADD_CLIENT}>
                    <Button
                      aria-label="Новый клиент"
                      icon={<PlusOutlined />}
                      onClick={() => {
                        clientForm.setFieldsValue({
                          kind: "person",
                          is_active: true,
                          name: "",
                          phone: "",
                          email: "",
                          inn: "",
                          legal_address: "",
                          note: "",
                        });
                        setClientModalOpen(true);
                      }}
                    >
                      Новый
                    </Button>
                  </RoleGate>
                </Space.Compact>
              </Form.Item>
            </Col>
            <Col xs={24} md={4}>
              <Form.Item name="urgency" label="Срочность" rules={[{ required: true }]}>
                <Select options={ORDER_URGENCY_OPTIONS} />
              </Form.Item>
            </Col>
            <Col xs={24} md={4}>
              <Form.Item name="promised_at" label="Срок">
                <Input type="datetime-local" />
              </Form.Item>
            </Col>
            <Col xs={24} md={4}>
              <Form.Item name="estimate" label="Оценка">
                <Input placeholder="0.00" />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="technician" label="Мастер">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  placeholder="Назначить сразу (необязательно)"
                  loading={techniciansQuery.isLoading}
                  options={technicians.map((user) => ({
                    value: user.id,
                    label: user.full_name || user.username,
                  }))}
                />
              </Form.Item>
            </Col>
          </Row>

          <Typography.Text strong style={{ display: "block", marginBottom: 8 }}>
            Оборудование
          </Typography.Text>
          <Form.List
            name="items"
            rules={[
              {
                validator: async (_, items) => {
                  if (!items || items.length < 1) {
                    return Promise.reject(new Error("Добавьте хотя бы одну позицию"));
                  }
                },
              },
            ]}
          >
            {(fields, { add, remove }, { errors }) => (
              <Space direction="vertical" style={{ width: "100%" }} size="small">
                <div
                  style={{
                    display: compact ? "none" : "grid",
                    gridTemplateColumns: TABLE_COLUMNS,
                    gap: 8,
                    padding: "4px 0",
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Аппарат</span>
                  <span>Неисправность</span>
                  <span>Комплектность</span>
                  <span>Внешний вид</span>
                  <span />
                </div>
                {fields.map((field, index) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns: compact ? "minmax(0,1fr)" : TABLE_COLUMNS,
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    {compact && <Typography.Text strong>Аппарат {index + 1}</Typography.Text>}
                    <Space.Compact style={{ width: "100%" }}>
                      <Form.Item
                        name={[field.name, "device"]}
                        rules={[{ required: true, message: "Выберите" }]}
                        noStyle
                      >
                        <Select
                          showSearch
                          optionFilterProp="label"
                          allowClear
                          disabled={!clientId}
                          loading={devicesQuery.isFetching}
                          placeholder={clientId ? "Оборудование" : "Сначала клиент"}
                          options={deviceOptions}
                          style={{ width: "100%" }}
                          notFoundContent={
                            clientId ? "Нет оборудования — создайте новое" : "Выберите клиента"
                          }
                        />
                      </Form.Item>
                      <RoleGate permission={PERM_ADD_DEVICE}>
                        <Button
                          icon={<PlusOutlined />}
                          aria-label="Новое оборудование"
                          disabled={!clientId}
                          onClick={() => {
                            setDeviceTargetIndex(index);
                            deviceForm.setFieldsValue({
                              kind: "",
                              brand: "",
                              model: "",
                              serial_number: "",
                              equipment_model: null,
                              equipment_revision: null,
                              site_id: null,
                              note: "",
                              is_active: true,
                            });
                            setDeviceModalOpen(true);
                          }}
                        />
                      </RoleGate>
                    </Space.Compact>
                    <Form.Item
                      label={compact ? "Неисправность" : undefined}
                      name={[field.name, "defect_declared"]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input.TextArea
                        rows={1}
                        autoSize={{ minRows: 1, maxRows: 3 }}
                        placeholder="Необязательно"
                      />
                    </Form.Item>
                    <Form.Item
                      label={compact ? "Комплектность" : undefined}
                      name={[field.name, "completeness"]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input placeholder="БП, сумка…" />
                    </Form.Item>
                    <Space direction="vertical" style={{ width: "100%" }}>
                      <Form.Item
                        label={compact ? "Внешний вид" : undefined}
                        name={[field.name, "appearance"]}
                        style={{ marginBottom: 0 }}
                      >
                        <Input placeholder="Царапины…" />
                      </Form.Item>
                      <Form.Item
                        label={compact ? "Место хранения" : undefined}
                        name={[field.name, "device_location"]}
                        style={{ marginBottom: 0 }}
                      >
                        <EquipmentSelect
                          path="orders/device-locations"
                          placeholder="Место хранения"
                        />
                      </Form.Item>
                    </Space>
                    <Button
                      type="text"
                      danger
                      icon={<DeleteOutlined />}
                      disabled={fields.length <= 1}
                      onClick={() => remove(field.name)}
                      aria-label="Удалить строку"
                    />
                  </div>
                ))}
                <Form.ErrorList errors={errors} />
                <Button
                  type="dashed"
                  icon={<PlusOutlined />}
                  disabled={!clientId}
                  onClick={() =>
                    add({
                      device: undefined,
                      defect_declared: "",
                      completeness: "",
                      appearance: "",
                    })
                  }
                  block
                >
                  Ещё аппарат
                </Button>
              </Space>
            )}
          </Form.List>

          <Space style={{ marginTop: 16 }}>
            <RoleGate permission={PERM_ADD_REPAIR_ORDER}>
              <Button type="primary" htmlType="submit" loading={createOrders.isPending}>
                Принять
              </Button>
            </RoleGate>
            <Button onClick={() => navigate("/orders")}>К заказам</Button>
          </Space>
        </Form>
      </Card>

      <Modal
        title="Новый клиент"
        open={clientModalOpen}
        onCancel={() => {
          setClientModalOpen(false);
          clientForm.resetFields();
        }}
        onOk={() => clientForm.submit()}
        confirmLoading={createClient.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        <Form<ClientWrite>
          form={clientForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              const client = await createClient.mutateAsync(values);
              const label = client.phone ? `${client.name} (${client.phone})` : client.name;
              changeClient(client.id, { value: client.id, label });
              notification.success({ message: "Клиент создан" });
              setClientModalOpen(false);
              clientForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(clientForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать клиента"),
              });
            }
          }}
        >
          <ClientFormFields kind={clientKind} />
        </Form>
      </Modal>

      <Modal
        title="Новое оборудование"
        open={deviceModalOpen}
        onCancel={() => {
          setDeviceModalOpen(false);
          setDeviceTargetIndex(null);
          deviceForm.resetFields();
        }}
        onOk={() => deviceForm.submit()}
        confirmLoading={createDevice.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        {clientId ? (
          <Form<DeviceWrite>
            form={deviceForm}
            layout="vertical"
            onFinish={async (values) => {
              try {
                const device = await createDevice.mutateAsync(values);
                const items = form.getFieldValue("items") as IntakeItem[];
                const index =
                  deviceTargetIndex ??
                  items.findIndex((row) => row.device == null) ??
                  items.length - 1;
                const next = [...items];
                const target = index >= 0 ? index : next.length - 1;
                next[target] = { ...next[target], device: device.id };
                form.setFieldsValue({ items: next });
                notification.success({ message: "Оборудование добавлено" });
                setDeviceModalOpen(false);
                setDeviceTargetIndex(null);
                deviceForm.resetFields();
              } catch (error) {
                applyApiFieldErrors(deviceForm, error);
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось добавить оборудование"),
                });
              }
            }}
          >
            <DeviceFormFields clientId={clientId} showActive={false} />
          </Form>
        ) : null}
      </Modal>
    </Space>
  );
}
