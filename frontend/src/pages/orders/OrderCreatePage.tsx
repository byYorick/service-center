import { newReplayKey } from "@/api/client";
import { readAttempt, storeAttempt } from "@/shared/intakeAttempt";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { useAuth } from "@/auth/useAuth";
import { routeId } from "@/shared/routeId";
import { usePrintIntakeLabels } from "@/api/hooks/usePrinting";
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
import type { Terms, IntakeItem, OrderFormValues } from "@/shared/intakeDraft";
import { IntakeStart, AttemptNotice, type IntakeSession } from "./IntakeStart";
import { useIntakeDraft } from "./useIntakeDraft";
import { useMemo, useState, useRef } from "react";
import { Link, useSearchParams, useNavigate, useBeforeUnload, useBlocker } from "react-router-dom";
import { getApiErrorDetail, isRequestRejected, isApiConflict } from "@/api/errors";
import { useCreateClient } from "@/api/hooks/useClients";
import { useClientDevices, useCreateClientDevice } from "@/api/hooks/useDevices";
import { useCreateOrdersBulk, useTechnicians } from "@/api/hooks/useOrders";
import type { ClientKind, ClientWrite, DeviceWrite, OrderBulkCreateWrite } from "@/api/types";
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
import { CaptureBar } from "@/components/MediaCapture/CaptureBar";
import type { CapturedMedia } from "@/components/MediaCapture/MediaCapture";
import { uploadOrderAttachment } from "@/api/hooks/useDiagnostics";

function termsPayload(values: Terms) {
  return {
    technician: values.technician ?? null,
    promised_at: values.promised_at?.toISOString() ?? null,
    estimate: values.estimate?.trim().replace(",", ".") || null,
  };
}

/**
 * Приём оборудования: один клиент — одна или несколько позиций (массовый приём).
 */
export function OrderCreatePage() {
  const { me } = useAuth();
  const [params] = useSearchParams();
  if (!me) return null;
  return (
    <IntakeStart key={me.id + ":" + params.toString()} user={me.id} linked={params.has("client")}>
      {(session) => <IntakeForm {...session} />}
    </IntakeStart>
  );
}

function IntakeForm({ user, initial, warning, reset }: IntakeSession) {
  const navigate = useNavigate();
  const { me, role, hasPermission } = useAuth();
  const printing = usePrintIntakeLabels();
  const canPrint = hasPermission("printing.add_printjob");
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
  const initialValues: OrderFormValues = initial ?? {
    client: presetClient,
    technician: role === "admin" ? user : undefined,
    urgency: "normal",
    items: [{ device: presetDevice, defect_declared: "", completeness: "", appearance: "" }],
  };
  const draft = useIntakeDraft(form, user, initialValues, Boolean(initial));
  const [clientForm] = Form.useForm<ClientWrite>();
  const [deviceForm] = Form.useForm<DeviceWrite>();
  const [clientModalOpen, setClientModalOpen] = useState(false);
  const [deviceModalOpen, setDeviceModalOpen] = useState(false);
  const [deviceTargetIndex, setDeviceTargetIndex] = useState<number | null>(null);
  const [selectedClientOption, setSelectedClientOption] = useState<EntityOption | null>(null);
  const [intakeMedia, setIntakeMedia] = useState<Record<number, CapturedMedia[]>>({});
  const fieldKeys = useRef<number[]>([]);

  const clientId = Form.useWatch("client", form) as number | undefined;
  const clientQuery = useClient(clientId);
  const client = clientQuery.data;
  const intakeItems = Form.useWatch("items", form) ?? [];
  const clientKind = Form.useWatch("kind", clientForm) as ClientKind | undefined;

  const dirty = () =>
    !submitted.current &&
    (Boolean(initial) ||
      draft.status !== "empty" ||
      form.isFieldsTouched() ||
      intakeItems.length > 1 ||
      Boolean(intakeItems[0]?.device && intakeItems[0].device !== presetDevice) ||
      (Boolean(clientId) && clientId !== presetClient) ||
      (clientModalOpen && clientForm.isFieldsTouched()) ||
      (deviceModalOpen && deviceForm.isFieldsTouched()) ||
      Object.values(intakeMedia).some((rows) => rows.length > 0));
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
        {printing.isPending && <p role="status">Отправляем этикетки на печать…</p>}
        {printing.isError && (
          <Alert
            type="warning"
            showIcon
            message="Заказы сохранены. Проверьте журнал печати перед повторной отправкой этикеток."
          />
        )}
        {accepted.map((order) => {
          const job = printing.data?.find((item) => item.object_ref === `order:${order.id}`);
          return (
            <section className="repair-box" key={order.id}>
              <Space wrap>
                <Link to={`/orders/${order.id}`}>{order.number}</Link>
                <span style={{ overflowWrap: "anywhere" }}>
                  {order.device_label} · {order.device_serial_number || "Без серийного номера"}
                </span>
                <PrintDocumentButton documentType="acceptance_act" objectId={order.id} />
                <PrintDocumentButton
                  documentType="acceptance_receipt"
                  objectId={order.id}
                  label="Квитанция"
                />
                <Typography.Text copyable={{ text: order.barcode }}>
                  Код {order.barcode}
                </Typography.Text>
                {job && (
                  <Typography.Text type={job.status === "failed" ? "danger" : "secondary"}>
                    {job.status === "failed"
                      ? `Ошибка печати. ${job.error}`
                      : job.status === "printed"
                        ? "Этикетка отправлена"
                        : "Этикетка в очереди"}
                  </Typography.Text>
                )}
                {canPrint && (
                  <PrintLabelButton
                    template="order"
                    objectId={order.id}
                    disabled={printing.isPending}
                  />
                )}
              </Space>
            </section>
          );
        })}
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
        onOk={() => {
          draft.finish();
          blocker.proceed?.();
        }}
        footer={(_, { OkBtn, CancelBtn }) => (
          <Space wrap>
            <CancelBtn />
            <OkBtn />
            {draft.status === "saved" && (
              <Button type="primary" onClick={() => blocker.proceed?.()}>
                Уйти с черновиком
              </Button>
            )}
          </Space>
        )}
      >
        Без сохранения строки приёмки будут удалены. Поля открытых диалогов не сохраняются. Уже
        созданные карточки клиента и устройств останутся в справочнике.
      </Modal>
      <header className="repair-title">
        <Typography.Title level={3}>Приём оборудования</Typography.Title>
        <span>На каждый аппарат будет создан отдельный заказ.</span>
      </header>
      {warning && <Alert type="warning" message={warning} />}
      {draft.status === "failed" && (
        <Alert
          type="warning"
          message="Черновик не сохранён. Проверьте доступ и свободное место в хранилище."
        />
      )}
      {draft.status === "expired" && (
        <Alert
          type="warning"
          message="Срок хранения черновика истёк. Измените форму для сохранения."
        />
      )}
      {attempt && (
        <AttemptNotice
          attempt={attempt}
          disabled={createOrders.isPending}
          onFinish={() => {
            draft.finish();
            clearAttempt();
            reset();
          }}
        />
      )}
      <Form<OrderFormValues>
        form={form}
        layout="vertical"
        scrollToFirstError
        className="intake-layout"
        disabled={createOrders.isPending}
        initialValues={initialValues}
        onFinish={async (values) => {
          if (
            !me ||
            sending.current ||
            submitted.current ||
            (attempt && attempt.client !== values.client)
          )
            return;
          if (
            !values.client ||
            !client?.is_active ||
            clientQuery.isError ||
            client.id !== values.client
          ) {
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
              device_location: item.device_location ?? undefined,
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
            submitted.current = true;
            draft.finish();
            clearAttempt();
            const created = result.items;
            const failed: string[] = [];
            for (const [index, order] of created.entries()) {
              for (const media of intakeMedia[fieldKeys.current[index]] ?? []) {
                const data = new FormData();
                data.set("file", media.file);
                data.set("kind", "intake");
                if (media.source) data.set("source", media.source);
                try {
                  await uploadOrderAttachment(order.id, data);
                } catch {
                  failed.push(order.number);
                }
              }
            }
            if (failed.length) {
              notification.warning({
                message: "Заказ принят, но часть снимков не загрузилась. Добавьте их в карточке.",
                description: [...new Set(failed)].join(", "),
              });
            }
            if (values.printLabels && canPrint) {
              printing.mutate({ ids: created.map((order) => order.id), key });
            } else if (created.length === 1) {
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
                        social: "",
                        email: "",
                        inn: "",
                        legal_address: "",
                        note: "",
                        skip_approval: false,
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
                {client.social && <span>{client.social}</span>}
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
                  {fields.map((field, index) => {
                    fieldKeys.current = fields.map((row) => row.key);
                    return (
                      <div key={field.key} className="intake-device">
                        {fields.length > 1 && (
                          <div className="repair-between">
                            <strong>Аппарат {index + 1}</strong>
                            <Button
                              type="text"
                              danger
                              icon={<DeleteOutlined />}
                              onClick={() => {
                                setIntakeMedia((current) => {
                                  const next = { ...current };
                                  delete next[field.key];
                                  return next;
                                });
                                remove(field.name);
                              }}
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
                                disabled={
                                  !clientId || createOrders.isPending || devicesQuery.isError
                                }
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
                                  clientId
                                    ? "Нет оборудования — создайте новое"
                                    : "Выберите клиента"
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
                        <CaptureBar
                          items={intakeMedia[field.key] ?? []}
                          onAdd={(media) =>
                            setIntakeMedia((current) => ({
                              ...current,
                              [field.key]: [...(current[field.key] ?? []), media],
                            }))
                          }
                          onRemove={(mediaIndex) =>
                            setIntakeMedia((current) => ({
                              ...current,
                              [field.key]: (current[field.key] ?? []).filter(
                                (_, i) => i !== mediaIndex,
                              ),
                            }))
                          }
                        />
                        {(fields.length > 1 || intakeItems[index]?.custom) && (
                          <div className="device-terms">
                            <Form.Item
                              name={[field.name, "custom"]}
                              valuePropName="checked"
                              noStyle
                            >
                              <Checkbox
                                onChange={(event) => {
                                  if (event.target.checked) {
                                    form.setFieldValue(
                                      ["items", field.name, "terms"],
                                      form.getFieldsValue([
                                        "technician",
                                        "promised_at",
                                        "estimate",
                                      ]),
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
                    );
                  })}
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
          {canPrint && (
            <Form.Item name="printLabels" valuePropName="checked">
              <Checkbox>
                {intakeItems.length > 1
                  ? "Печатать этикетку для каждого аппарата"
                  : "Печатать этикетку с кодом и штрихкодом"}
              </Checkbox>
            </Form.Item>
          )}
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
            {draft.status === "saved" && (
              <>
                <Typography.Text type="secondary" role="status">
                  Черновик в этой вкладке · 8 ч
                </Typography.Text>
                <Button
                  type="text"
                  danger
                  block
                  onClick={() =>
                    modal.confirm({
                      title: "Удалить черновик?",
                      content: "Поля приёмки очистятся. Карточки клиента и оборудования останутся.",
                      okText: "Удалить",
                      cancelText: "Отмена",
                      onOk: () => {
                        draft.finish();
                        reset();
                      },
                    })
                  }
                >
                  Удалить черновик
                </Button>
              </>
            )}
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
