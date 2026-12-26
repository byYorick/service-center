import { newReplayKey } from "@/api/client";
import { readAttempt, storeAttempt } from "@/shared/intakeAttempt";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { useAuth } from "@/auth/useAuth";
import { routeId } from "@/shared/routeId";
import { useClient } from "@/api/hooks/useClients";
import type { RepairOrder } from "@/api/types";
import {
  Alert,
  Button,
  Checkbox,
  DatePicker,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Typography,
} from "antd";
import { modal, notification } from "@/shared/feedback";
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import type { Dayjs } from "dayjs";
import { useMemo, useState, useRef } from "react";
import { Link, useSearchParams, useNavigate, useBeforeUnload, useBlocker } from "react-router-dom";
import { getApiErrorDetail, isRequestRejected, isApiConflict } from "@/api/errors";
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

type Terms = {
  technician?: number | null;
  promised_at?: Dayjs | null;
  estimate?: string;
};

function termsPayload(values: Terms) {
  return {
    technician: values.technician ?? null,
    promised_at: values.promised_at?.toISOString() ?? null,
    estimate: values.estimate?.trim().replace(",", ".") || null,
  };
}

type IntakeItem = {
  custom?: boolean;
  terms?: Terms;
  device?: number;
  device_location?: number | null;
  defect_declared?: string;
  completeness?: string;
  appearance?: string;
};

type OrderFormValues = Terms & {
  client: number;
  urgency: OrderUrgency;
  items: IntakeItem[];
};

/**
 * Приём оборудования: один клиент — одна или несколько позиций (массовый приём).
 */
export function OrderCreatePage() {
  const navigate = useNavigate();
  const { me, role } = useAuth();
  const [params] = useSearchParams();
  const presetClient = routeId(params.get("client") ?? undefined);
  const presetDevice = presetClient ? routeId(params.get("device") ?? undefined) : undefined;
  const [accepted, setAccepted] = useState<RepairOrder[]>([]);

  const [attempt, setAttempt] = useState(() => readAttempt(me?.id));
  function clearAttempt() {
    storeAttempt(null);
    setAttempt(null);
  }
  const sending = useRef(false);
  const focusAfterDialog = useRef<number | null>(null);
  const submitted = useRef(false);
  const [form] = Form.useForm<OrderFormValues>();
  const [clientForm] = Form.useForm<ClientWrite>();
  const [deviceForm] = Form.useForm<DeviceWrite>();
  const [clientModalOpen, setClientModalOpen] = useState(false);
  const [deviceModalOpen, setDeviceModalOpen] = useState(false);
  const [deviceTargetIndex, setDeviceTargetIndex] = useState<number | null>(null);
  const [selectedClientOption, setSelectedClientOption] = useState<EntityOption | null>(null);

  const clientId = Form.useWatch("client", form) as number | undefined;
  const clientQuery = useClient(clientId);
  const client = clientQuery.data;
  const intakeItems = Form.useWatch("items", form) ?? [];
  const clientKind = Form.useWatch("kind", clientForm) as ClientKind | undefined;

  const dirty = () =>
    !submitted.current &&
    (form.isFieldsTouched() ||
      intakeItems.length > 1 ||
      Boolean(intakeItems[0]?.device && intakeItems[0].device !== presetDevice) ||
      (Boolean(clientId) && clientId !== presetClient) ||
      (clientModalOpen && clientForm.isFieldsTouched()) ||
      (deviceModalOpen && deviceForm.isFieldsTouched()));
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
  const devicesQuery = useClientDevices(
    clientId,
    {
      page_size: 200,
      is_active: true,
    },
    true,
  );
  const techniciansQuery = useTechnicians();
  const technicians = techniciansQuery.data ?? [];

  function renderTerms(index?: number) {
    const path = (key: keyof Terms) => (index === undefined ? key : [index, "terms", key]);
    return (
      <>
        {" "}
        <Form.Item name={path("technician")} label="Мастер">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="Назначить позже"
            loading={techniciansQuery.isLoading}
            options={technicians.map((user) => ({
              value: user.id,
              label: (user.full_name || user.username) + (user.id === me?.id ? " (я)" : ""),
            }))}
          />
        </Form.Item>
        <Form.Item name={path("promised_at")} label="Обещанный срок">
          <DatePicker
            style={{ width: "100%" }}
            showTime={{ format: "HH:mm" }}
            format="DD.MM.YYYY HH:mm"
            placeholder="Дата и время"
          />
        </Form.Item>
        <Form.Item
          name={path("estimate")}
          label={
            index !== undefined
              ? "Оценка аппарата"
              : intakeItems.length > 1
                ? "Оценка за каждый аппарат"
                : "Предварительная оценка"
          }
          rules={[
            {
              pattern: /^\d{1,10}([.,]\d{1,2})?$/,
              message: "Укажите сумму с точностью до копеек",
            },
          ]}
        >
          <Input inputMode="decimal" placeholder="Можно указать позже" suffix="₽" />
        </Form.Item>
      </>
    );
  }

  const deviceOptions = useMemo(
    () =>
      (devicesQuery.data?.results ?? []).map((device) => ({
        value: device.id,
        label: [
          device.kind,
          device.brand,
          device.equipment_model_name ?? device.model,
          device.equipment_revision_code,
          device.serial_number || "Без номера · №" + device.id,
        ]
          .filter(Boolean)
          .join(" · "),
      })),
    [devicesQuery.data?.results],
  );

  function focusRow(index: number, field = "defect_declared") {
    requestAnimationFrame(() => document.getElementById(`items_${index}_${field}`)?.focus());
  }

  const step = !clientId ? 1 : intakeItems.some((item) => !item.device) ? 2 : 3;

  function pickDevice(id: number) {
    const target = deviceTargetIndex ?? 0;
    form.setFieldValue(["items", target, "device"], id);
    focusAfterDialog.current = target;
    setDeviceModalOpen(false);
    setDeviceTargetIndex(null);
    deviceForm.resetFields();
  }
  if (accepted.length)
    return (
      <div className="repair-page">
        <Typography.Title level={3}>Принято аппаратов · {accepted.length}</Typography.Title>
        {accepted.map((order) => (
          <section className="repair-box" key={order.id}>
            <Space wrap>
              <Link to={`/orders/${order.id}`}>{order.number}</Link>
              <span style={{ overflowWrap: "anywhere" }}>
                {order.device_label} · {order.device_serial_number || "Без серийного номера"}
              </span>
              <PrintDocumentButton
                documentType="acceptance_receipt"
                objectId={order.id}
                label="Квитанция"
              />
              <PrintLabelButton template="order" objectId={order.id} />
            </Space>
          </section>
        ))}
        <Link to={`/orders?client=${accepted[0].client}`}>Все заказы клиента</Link>
        <Button
          onClick={() => {
            window.location.replace("/orders/intake");
          }}
        >
          Новая приёмка
        </Button>
      </div>
    );
  return (
    <div className="repair-page">
      <OrdersTabs />
      <Modal
        open={blocker.state === "blocked"}
        title="Покинуть приёмку?"
        okText="Уйти без сохранения"
        cancelText="Остаться"
        onCancel={() => blocker.reset?.()}
        onOk={() => blocker.proceed?.()}
      >
        Строки приёмки будут потеряны. Уже созданные карточки клиента и устройств останутся в
        справочнике.
      </Modal>
      <header className="repair-title">
        <Typography.Title level={3}>Приём оборудования</Typography.Title>
        <span>На каждый аппарат будет создан отдельный заказ.</span>
      </header>
      {attempt && (
        <Alert
          type="warning"
          showIcon
          message="Результат приёмки неизвестен"
          description={
            <Space direction="vertical">
              <Link target="_blank" rel="noopener" to={`/orders?client=${attempt.client}`}>
                Сверить заказы клиента
              </Link>
              <span>
                Если заказы уже есть, не оформляйте их снова. Для повтора с теми же данными нажмите
                «Принять». Изменённый запрос может быть отклонён.
              </span>
              <Button disabled={createOrders.isPending} onClick={clearAttempt}>
                Сверил, завершить попытку
              </Button>
            </Space>
          }
        />
      )}
      <Form<OrderFormValues>
        form={form}
        layout="vertical"
        scrollToFirstError
        className="intake-layout"
        disabled={createOrders.isPending}
        initialValues={{
          client: presetClient,
          technician: role === "admin" ? me?.id : undefined,
          urgency: "normal",
          items: [{ device: presetDevice, defect_declared: "", completeness: "", appearance: "" }],
        }}
        onFinish={async (values) => {
          if (
            !me ||
            sending.current ||
            submitted.current ||
            (attempt && attempt.client !== values.client)
          )
            return;
          if (!client?.is_active || clientQuery.isError || client.id !== values.client) {
            notification.error({ message: "Проверьте выбранного клиента" });
            return;
          }
          if (
            devicesQuery.isFetching ||
            devicesQuery.isError ||
            values.items.some((row) => !deviceOptions.some((option) => option.value === row.device))
          ) {
            notification.error({
              message: "Выберите доступный аппарат этого клиента в каждой строке",
            });
            return;
          }
          const payload: OrderBulkCreateWrite = {
            client: values.client,
            urgency: values.urgency,
            ...termsPayload(values),
            discount: "0.00",
            diagnosis: "",
            items: values.items.map((item) => ({
              ...(item.custom ? termsPayload(item.terms ?? {}) : {}),
              device: item.device as number,
              device_location: item.device_location,
              defect_declared: item.defect_declared ?? "",
              completeness: item.completeness ?? "",
              appearance: item.appearance ?? "",
            })),
          };
          const key = attempt?.key ?? newReplayKey();
          try {
            sending.current = true;
            if (!storeAttempt({ user: me.id, client: values.client, key })) {
              notification.warning({
                message: "Хранилище недоступно. После обновления сверьте заказы клиента.",
              });
            }
            const result = await createOrders.mutateAsync({ payload, key });
            clearAttempt();
            submitted.current = true;
            const created = result.items;
            if (created.length === 1) {
              notification.success({
                key: "intake-result",
                message: `Заказ ${created[0].number} принят`,
              });
              navigate(`/orders/${created[0].id}`, { replace: true });
              return;
            }
            notification.success({
              key: "intake-result",
              message: `Принято заказов: ${created.length}`,
              description: created.map((order) => order.number).join(", "),
            });
            setAccepted(created);
          } catch (error) {
            sending.current = false;
            if (isRequestRejected(error) && !isApiConflict(error) && !attempt) clearAttempt();
            else setAttempt({ user: me.id, client: values.client, key });
            applyApiFieldErrors(form, error);
            notification.error({
              key: "intake-result",
              message: getApiErrorDetail(error, "Не удалось принять оборудование"),
            });
          }
        }}
      >
        <div className="intake-main">
          <section className="repair-box">
            <h4 className="intake-heading">
              <b aria-current={step === 1 ? "step" : undefined}>1</b>
              <label htmlFor="client">Клиент</label>
            </h4>
            {/* Смена клиента может требовать подтверждения. Проверяем выбранное значение при отправке. */}
            <Form.Item style={{ marginBottom: 0 }}>
              <Space.Compact style={{ width: "100%" }}>
                <Form.Item
                  name="client"
                  trigger="onSelectClient"
                  validateTrigger={[]}
                  noStyle
                  rules={[{ required: true, message: "Выберите клиента" }]}
                >
                  <EntitySelect
                    entity="client"
                    autoFocus
                    placeholder="Поиск по имени или телефону"
                    extraOptions={
                      client
                        ? [
                            {
                              value: client.id,
                              label: [client.name, client.phone].filter(Boolean).join(" · "),
                            },
                          ]
                        : selectedClientOption
                          ? [selectedClientOption]
                          : undefined
                    }
                    onChange={changeClient}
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
                    Новый клиент
                  </Button>
                </RoleGate>
              </Space.Compact>
            </Form.Item>
            {clientId && (clientQuery.isError || client?.is_active === false) && (
              <Alert type="error" message="Клиент недоступен. Выберите активную карточку." />
            )}
            {client && (
              <Space wrap style={{ marginTop: 8, overflowWrap: "anywhere" }}>
                {client.phone && <a href={`tel:${client.phone}`}>{client.phone}</a>}
                {client.email && <a href={`mailto:${client.email}`}>{client.email}</a>}
                <Link target="_blank" to={`/clients/${client.id}`}>
                  Карточка клиента
                </Link>
                <Link target="_blank" to={`/orders?client=${client.id}`}>
                  История заказов
                </Link>
              </Space>
            )}
          </section>
          <section className="repair-box">
            <h4 className="intake-heading">
              <b aria-current={step === 2 ? "step" : undefined}>2</b>Оборудование
            </h4>
            {clientId && devicesQuery.isFetching && (
              <span role="status">Загружаем оборудование…</span>
            )}
            {devicesQuery.isSuccess && !devicesQuery.isFetching && !deviceOptions.length && (
              <p role="status">У клиента пока нет активного оборудования. Нажмите «Новое».</p>
            )}
            {devicesQuery.isError && (
              <Alert
                type="error"
                message="Не удалось загрузить устройства клиента"
                action={<Button onClick={() => void devicesQuery.refetch()}>Повторить</Button>}
              />
            )}
            <Form.List
              name="items"
              rules={[
                {
                  validator: async (_, items) => {
                    const ids = (items ?? [])
                      .map((item: IntakeItem) => item?.device)
                      .filter(Boolean);
                    if (new Set(ids).size !== ids.length)
                      throw new Error("Аппарат уже добавлен в эту приёмку");
                    if (!items || items.length < 1) {
                      return Promise.reject(new Error("Добавьте хотя бы одну позицию"));
                    }
                  },
                },
              ]}
            >
              {(fields, { add, remove }, { errors }) => (
                <Space direction="vertical" style={{ width: "100%" }} size="small">
                  {devicesQuery.isSuccess &&
                    !devicesQuery.isFetching &&
                    deviceOptions.length > 0 && (
                      <div
                        className="intake-choices"
                        role="group"
                        aria-label="Оборудование клиента"
                      >
                        {deviceOptions.slice(0, 6).map(({ value, label }) => (
                          <Button
                            key={value}
                            icon={<PlusOutlined />}
                            disabled={intakeItems.some((row) => row.device === value)}
                            onClick={() => {
                              const index = intakeItems.findIndex((row) => !row.device);
                              if (index < 0) add({ device: value });
                              else form.setFieldValue(["items", index, "device"], value);
                              focusRow(index < 0 ? fields.length : index);
                            }}
                          >
                            {label}
                          </Button>
                        ))}
                        {deviceOptions.length > 6 && (
                          <span>Все аппараты доступны в поле «Аппарат».</span>
                        )}
                      </div>
                    )}
                  {fields.map((field, index) => (
                    <div key={field.key} className="intake-device">
                      {fields.length > 1 && (
                        <div className="repair-between">
                          <strong>Аппарат {index + 1}</strong>
                          <Button
                            type="text"
                            danger
                            icon={<DeleteOutlined />}
                            onClick={() => remove(field.name)}
                            aria-label={"Удалить аппарат " + (index + 1)}
                          >
                            Удалить
                          </Button>
                        </div>
                      )}
                      <Form.Item label="Аппарат" required htmlFor={"items_" + index + "_device"}>
                        <Space.Compact style={{ width: "100%" }}>
                          <Form.Item
                            name={[field.name, "device"]}
                            rules={[{ required: true, message: "Выберите оборудование" }]}
                            noStyle
                          >
                            <Select
                              showSearch
                              optionFilterProp="label"
                              allowClear
                              disabled={!clientId || createOrders.isPending || devicesQuery.isError}
                              loading={devicesQuery.isFetching}
                              placeholder={clientId ? "Оборудование" : "Сначала выберите клиента"}
                              optionRender={({ label }) => (
                                <span className="intake-option">{label}</span>
                              )}
                              options={deviceOptions.map((option) => ({
                                ...option,
                                disabled: intakeItems.some(
                                  (row, i) => i !== index && row?.device === option.value,
                                ),
                              }))}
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
                            >
                              Новое
                            </Button>
                          </RoleGate>
                        </Space.Compact>
                      </Form.Item>
                      {intakeItems[index]?.device && (
                        <Link target="_blank" to={`/orders?device=${intakeItems[index].device}`}>
                          История ремонтов аппарата
                        </Link>
                      )}
                      <Form.Item
                        label="Неисправность со слов клиента"
                        name={[field.name, "defect_declared"]}
                      >
                        <Input.TextArea
                          autoSize={{ minRows: 2, maxRows: 5 }}
                          placeholder="Например, не включается после зарядки"
                        />
                      </Form.Item>
                      <details
                        className="intake-details"
                        open={window.matchMedia("(min-width: 768px)").matches}
                      >
                        <summary>Комплект, внешний вид и хранение</summary>
                        <div className="intake-pair">
                          <Form.Item label="Комплектность" name={[field.name, "completeness"]}>
                            <Input placeholder="БП, сумка…" />
                          </Form.Item>
                          <Form.Item label="Внешний вид" name={[field.name, "appearance"]}>
                            <Input placeholder="Царапины, сколы…" />
                          </Form.Item>
                        </div>
                        <Form.Item
                          label="Место хранения"
                          name={[field.name, "device_location"]}
                          style={{ marginBottom: 0 }}
                        >
                          <EquipmentSelect
                            path="orders/device-locations"
                            placeholder="Выберите место хранения"
                          />
                        </Form.Item>
                      </details>
                      {(fields.length > 1 || intakeItems[index]?.custom) && (
                        <div className="device-terms">
                          <Form.Item name={[field.name, "custom"]} valuePropName="checked" noStyle>
                            <Checkbox
                              onChange={(event) => {
                                if (event.target.checked) {
                                  form.setFieldValue(
                                    ["items", field.name, "terms"],
                                    form.getFieldsValue(["technician", "promised_at", "estimate"]),
                                  );
                                }
                              }}
                            >
                              Свои условия для аппарата {index + 1}
                            </Checkbox>
                          </Form.Item>
                          {intakeItems[index]?.custom && (
                            <div className="terms-fields">{renderTerms(field.name)}</div>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                  <Form.ErrorList errors={errors} />
                  <Button
                    type="link"
                    className="intake-add"
                    icon={<PlusOutlined />}
                    disabled={!clientId}
                    onClick={() => {
                      add({
                        device: undefined,
                        defect_declared: "",
                        completeness: "",
                        appearance: "",
                      });
                      focusRow(fields.length, "device");
                    }}
                  >
                    Ещё аппарат
                  </Button>
                </Space>
              )}
            </Form.List>
          </section>
        </div>
        <aside className="repair-box intake-options">
          <h4 className="intake-heading">
            <b aria-current={step === 3 ? "step" : undefined}>3</b>
            {intakeItems.length > 1 ? "Общие условия" : "Условия ремонта"}
          </h4>
          {renderTerms()}
          <Form.Item name="urgency" label="Срочность" rules={[{ required: true }]}>
            <Select options={ORDER_URGENCY_OPTIONS} />
          </Form.Item>
          <div className="intake-submit">
            <RoleGate permission={PERM_ADD_REPAIR_ORDER}>
              <Button
                type="primary"
                block
                onClick={() => form.submit()}
                disabled={
                  devicesQuery.isFetching ||
                  devicesQuery.isError ||
                  Boolean(attempt && attempt.client !== clientId)
                }
                loading={createOrders.isPending}
              >
                {intakeItems.length > 1 ? "Принять (" + intakeItems.length + ")" : "Принять"}
              </Button>
            </RoleGate>
            <Button type="text" block onClick={() => navigate("/orders")}>
              К заказам
            </Button>
          </div>
        </aside>
      </Form>

      <Modal
        title="Новый клиент"
        open={clientModalOpen}
        onCancel={() => {
          if (createClient.isPending) return;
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
          <ClientFormFields
            kind={clientKind}
            onPick={(row) => {
              changeClient(row.id, { value: row.id, label: row.name });
              setClientModalOpen(false);
              clientForm.resetFields();
            }}
          />
        </Form>
      </Modal>

      <Modal
        title="Новое оборудование"
        open={deviceModalOpen}
        afterClose={() => {
          if (focusAfterDialog.current !== null) focusRow(focusAfterDialog.current);
          focusAfterDialog.current = null;
        }}
        onCancel={() => {
          if (createDevice.isPending) return;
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
                pickDevice(device.id);
                notification.success({ message: "Оборудование добавлено" });
              } catch (error) {
                applyApiFieldErrors(deviceForm, error);
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось добавить оборудование"),
                });
              }
            }}
          >
            <DeviceFormFields
              clientId={clientId}
              showActive={false}
              onPick={(device) => pickDevice(device.id)}
            />
          </Form>
        ) : null}
      </Modal>
    </div>
  );
}
