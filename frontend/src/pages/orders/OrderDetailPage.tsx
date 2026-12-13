import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
} from "antd";
import { JournalPanel } from "./diagnostics/JournalPanel";
import { ApprovalPanel } from "./diagnostics/ApprovalPanel";
import { AttachmentPanel } from "./diagnostics/AttachmentPanel";
import { OrderEquipmentPanel } from "@/pages/equipment/OrderEquipmentPanel";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  offerDocumentPrint,
  resolveClosureDocumentTarget,
  useOpenDocument,
} from "@/api/hooks/useDocuments";
import { useOrderLoaners, usePendingLoanerWarning } from "@/api/hooks/useLoaners";
import {
  useAddOrderParts,
  useAddOrderWorks,
  useAssignTechnician,
  useOpenWarrantyReturn,
  useOrder,
  useOrderHistory,
  useRemoveOrderPart,
  useRemoveOrderWork,
  useTechnicians,
  useTransitionOrder,
  useUpdateOrder,
} from "@/api/hooks/useOrders";
import { useWorkTypes } from "@/api/hooks/useWorkTypes";
import type {
  OrderPart,
  OrderStatus,
  OrderStatusChange,
  OrderUrgency,
  OrderWork,
  RepairOrder,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { applyApiFieldErrors } from "@/shared/form";
import {
  ORDER_STATUS_LABELS,
  ORDER_TRANSITION_ACTION_LABELS,
  ORDER_URGENCY_LABELS,
  ORDER_URGENCY_OPTIONS,
} from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import {
  PERM_ADD_ORDER_PART,
  PERM_CHANGE_REPAIR_ORDER,
  PERM_CLOSE_ORDER_WITH_DEBT,
  PERM_VIEW_COST,
  canIssueOrders,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { QualityPanel } from "./quality/QualityPanel";
import { OrderLoanersPanel } from "./OrderLoanersPanel";
import { hasActivePartsWorkflow } from "./orderPartsWorkflow";
import { OrderRequirementsPanel } from "./OrderRequirementsPanel";
import { OrderPaymentsPanel } from "./OrderPaymentsPanel";
import { UsedAlternativeDialog } from "./UsedAlternativeDialog";

type WorkRowValues = {
  work_type?: number;
  quantity?: string;
  price?: string;
  discount?: string;
  duration_minutes?: number;
};

type WorksFormValues = {
  items: WorkRowValues[];
};

type PartRowValues = {
  part?: number;
  warehouse?: number;
  quantity?: string;
  price?: string;
};

type PartsFormValues = {
  items: PartRowValues[];
};

type MetaFormValues = {
  diagnosis: string;
  completeness: string;
  appearance: string;
  urgency: OrderUrgency;
  promised_at?: string | null;
  discount: string;
  estimate?: string | null;
  warranty_days: number;
};

type WarrantyFormValues = {
  defect_declared: string;
  comment?: string;
};

function TotalsPanel({ order, canViewCost }: { order: RepairOrder; canViewCost: boolean }) {
  // Итоги только с сервера (BR-18 / AR-24) — не пересчитываем в браузере.
  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Работы">{formatMoney(order.works_total)}</Descriptions.Item>
        <Descriptions.Item label="Запчасти">{formatMoney(order.parts_total)}</Descriptions.Item>
        <Descriptions.Item label="Подмена">{formatMoney(order.loaner_total)}</Descriptions.Item>
        <Descriptions.Item label="Скидка">{formatMoney(order.discount)}</Descriptions.Item>
        <Descriptions.Item label="Итого">
          <Typography.Text strong>{formatMoney(order.total)}</Typography.Text>
        </Descriptions.Item>
        {canViewCost && order.cost_total != null ? (
          <Descriptions.Item label="Себестоимость">
            {formatMoney(order.cost_total)}
          </Descriptions.Item>
        ) : null}
        {canViewCost && order.margin != null ? (
          <Descriptions.Item label="Маржа">{formatMoney(order.margin)}</Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Оплачено">{formatMoney(order.paid)}</Descriptions.Item>
        <Descriptions.Item label="Зачтено залогом">
          {formatMoney(order.deposit_applied)}
        </Descriptions.Item>
        <Descriptions.Item label="Долг">
          <Typography.Text type={isPositiveMoney(order.debt) ? "danger" : undefined}>
            {formatMoney(order.debt)}
          </Typography.Text>
        </Descriptions.Item>
      </Descriptions>
    </Card>
  );
}

export function OrderDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const orderId = id ? Number.parseInt(id, 10) : undefined;
  const validId = Number.isFinite(orderId) ? orderId : undefined;

  const { hasPermission, role, permissions } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canAssignTechnician = role === "admin" || role === "receptionist";
  const canOpenWarranty = role === "admin" || role === "receptionist";
  const canIssueWithDebt = hasPermission(PERM_CLOSE_ORDER_WITH_DEBT);
  const showIssueQueue = canIssueOrders(role, permissions);

  const orderQuery = useOrder(validId);
  const historyQuery = useOrderHistory(validId);
  const loanersQuery = useOrderLoaners(validId);
  const { hasPending: hasPendingLoaner, pendingCount: pendingLoanerCount } =
    usePendingLoanerWarning(validId);
  const transition = useTransitionOrder();
  const openWarranty = useOpenWarrantyReturn();
  const openDocument = useOpenDocument();
  const updateOrder = useUpdateOrder();
  const assignTechnician = useAssignTechnician();
  const addWorks = useAddOrderWorks(validId ?? 0);
  const removeWork = useRemoveOrderWork(validId ?? 0);
  const addParts = useAddOrderParts(validId ?? 0);
  const removePart = useRemoveOrderPart(validId ?? 0);

  const workTypesQuery = useWorkTypes({ is_active: true, page_size: 200 });
  const techniciansQuery = useTechnicians({ enabled: canAssignTechnician });
  const technicians = techniciansQuery.data ?? [];

  const [transitionTarget, setTransitionTarget] = useState<OrderStatus | null>(null);
  const [transitionComment, setTransitionComment] = useState("");
  const [issuedWithDebt, setIssuedWithDebt] = useState(false);
  const [warrantyOpen, setWarrantyOpen] = useState(false);
  const [workOpen, setWorkOpen] = useState(false);
  const [partOpen, setPartOpen] = useState(false);
  const [alternativeLine, setAlternativeLine] = useState<OrderPart>();
  const [workForm] = Form.useForm<WorksFormValues>();
  const [partForm] = Form.useForm<PartsFormValues>();
  const [metaForm] = Form.useForm<MetaFormValues>();
  const [warrantyForm] = Form.useForm<WarrantyFormValues>();

  const order = orderQuery.data;
  const readonly = Boolean(order?.is_readonly);

  const workColumns: ColumnsType<OrderWork> = [
    { title: "Работа", dataIndex: "work_type_name", key: "work_type_name" },
    {
      title: "Минуты",
      dataIndex: "duration_minutes",
      render: (value: number | null) => value ?? "—",
    },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Цена",
      dataIndex: "price",
      key: "price",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Скидка",
      dataIndex: "discount",
      key: "discount",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Сумма",
      dataIndex: "line_total",
      key: "line_total",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "",
      key: "actions",
      render: (_, row) =>
        readonly ? null : (
          <Popconfirm
            title="Удалить работу?"
            onConfirm={async () => {
              try {
                await removeWork.mutateAsync(row.id);
                notification.success({ message: "Работа удалена" });
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить работу"),
                });
              }
            }}
          >
            <Button type="link" danger size="small">
              Удалить
            </Button>
          </Popconfirm>
        ),
    },
  ];

  const partColumns: ColumnsType<OrderPart> = [
    {
      title: "Артикул",
      dataIndex: "part_article",
      key: "part_article",
      render: (v: string, row) => (
        <Space size={4}>
          <span>{v}</span>
          {row.is_consignment ? <Tag color="orange">Давальческая</Tag> : null}
          {row.reservation != null && <Tag color="blue">Из резерва</Tag>}
          {row.alternative != null && <Tag color="geekblue">Аналог</Tag>}
        </Space>
      ),
    },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Цена",
      dataIndex: "price",
      key: "price",
      render: (v: string, row) =>
        row.is_consignment ? (
          <Typography.Text type="secondary">{formatMoney("0.00")} · не в сумме</Typography.Text>
        ) : (
          formatMoney(v)
        ),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null, row: OrderPart) =>
              row.is_consignment ? formatMoney("0.00") : v != null ? formatMoney(v) : "—",
          } satisfies ColumnsType<OrderPart>[number],
        ]
      : []),
    {
      title: "Сумма",
      dataIndex: "line_total",
      key: "line_total",
      render: (v: string, row) =>
        row.is_consignment ? (
          <Typography.Text type="secondary">{formatMoney("0.00")}</Typography.Text>
        ) : (
          formatMoney(v)
        ),
    },
    {
      title: "",
      key: "actions",
      render: (_, row) =>
        !readonly && hasPermission(PERM_ADD_ORDER_PART) ? (
          <Button type="link" size="small" onClick={() => setAlternativeLine(row)}>
            {row.alternative == null ? "Отметить аналог" : "Уточнить аналог"}
          </Button>
        ) : null,
    },
    {
      title: "",
      key: "remove",
      render: (_, row) =>
        readonly || (row.reservation != null && order && !hasActivePartsWorkflow(order)) ? null : (
          <Popconfirm
            title={
              row.reservation != null
                ? "Вернуть деталь в зону ремонта?"
                : "Вернуть запчасть на склад?"
            }
            onConfirm={async () => {
              try {
                await removePart.mutateAsync(row.id);
                notification.success({ message: "Запчасть возвращена" });
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить позицию"),
                });
              }
            }}
          >
            <Button type="link" danger size="small">
              Удалить
            </Button>
          </Popconfirm>
        ),
    },
  ];

  const historyColumns: ColumnsType<OrderStatusChange> = [
    {
      title: "Когда",
      dataIndex: "created_at",
      key: "created_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Из",
      dataIndex: "from_status",
      key: "from_status",
      render: (v: string) => (v ? (ORDER_STATUS_LABELS[v as OrderStatus] ?? v) : "—"),
    },
    {
      title: "В",
      dataIndex: "to_status",
      key: "to_status",
      render: (v: string) => ORDER_STATUS_LABELS[v as OrderStatus] ?? v,
    },
    {
      title: "Кто",
      dataIndex: "user_name",
      key: "user_name",
      render: (v: string | undefined, row) => v || `#${row.user}`,
    },
    { title: "Комментарий", dataIndex: "comment", key: "comment" },
  ];

  if (!validId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор заказа" />;
  }

  if (orderQuery.isLoading) {
    return <Spin />;
  }

  if (orderQuery.isError || !order) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(orderQuery.error, "Не удалось загрузить заказ")}
      />
    );
  }

  const transitions = (order.available_transitions ?? []).filter(
    (status): status is OrderStatus => status in ORDER_STATUS_LABELS,
  );

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Space direction="vertical" size={4}>
          <Link to="/orders">← К списку заказов</Link>
          <Space align="center" wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              Заказ {order.number}
            </Typography.Title>
            <Tag color={order.is_overdue ? "error" : "blue"}>
              {ORDER_STATUS_LABELS[order.status] ?? order.status}
            </Tag>
            {order.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
            {order.urgency === "urgent" ? <Tag color="magenta">Срочный</Tag> : null}
            {order.issued_with_debt ? <Tag color="warning">Выдан с долгом</Tag> : null}
            {order.warranty_of ? (
              <Tag>
                Гарантия по{" "}
                <Link to={`/orders/${order.warranty_of}`}>
                  {order.warranty_of_number ?? `#${order.warranty_of}`}
                </Link>
              </Tag>
            ) : null}
            {readonly ? <Tag>Только чтение</Tag> : null}
          </Space>
          <Typography.Text type="secondary">Штрихкод: {order.barcode}</Typography.Text>
        </Space>
        <Space wrap>
          {showIssueQueue && order.status === "ready" ? (
            <Link to={`/orders/issue?client=${order.client}`}>
              <Button>К выдаче</Button>
            </Link>
          ) : null}
          <PrintLabelButton template="order" objectId={order.id} />
          <PrintDocumentButton
            documentType="acceptance_receipt"
            objectId={order.id}
            label="Квитанция"
          />
          {order.closure_type === "repair" ||
          order.status === "ready" ||
          order.status === "issued" ? (
            <PrintDocumentButton documentType="work_act" objectId={order.id} label="Акт работ" />
          ) : null}
          {canOpenWarranty && order.status === "issued" ? (
            <Button
              onClick={() => {
                warrantyForm.setFieldsValue({ defect_declared: "", comment: "" });
                setWarrantyOpen(true);
              }}
            >
              Гарантийный возврат
            </Button>
          ) : null}
          {transitions.map((toStatus) => (
            <Button
              key={toStatus}
              type={toStatus === "in_repair" || toStatus === "issued" ? "primary" : "default"}
              onClick={() => {
                setTransitionTarget(toStatus);
                setTransitionComment("");
                setIssuedWithDebt(false);
              }}
            >
              {ORDER_TRANSITION_ACTION_LABELS[toStatus] ??
                ORDER_STATUS_LABELS[toStatus] ??
                toStatus}
            </Button>
          ))}
        </Space>
      </Space>

      <Row gutter={[24, 24]}>
        <Col xs={24} lg={16}>
          <Space direction="vertical" size="large" style={{ width: "100%" }}>
            <OrderEquipmentPanel
              order={order}
              editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
            />
            <Card title="Реквизиты" size="small">
              <Descriptions column={{ xs: 1, sm: 2 }} size="small">
                <Descriptions.Item label="Клиент">
                  {order.client_name ? (
                    <Link to={`/clients/${order.client}`}>{order.client_name}</Link>
                  ) : (
                    `#${order.client}`
                  )}
                  {order.client_phone ? ` · ${order.client_phone}` : ""}
                </Descriptions.Item>
                <Descriptions.Item label="Оборудование">
                  {order.device_label || `#${order.device}`}
                </Descriptions.Item>
                <Descriptions.Item label="Принят">
                  {dayjs(order.accepted_at).format("DD.MM.YYYY HH:mm")}
                </Descriptions.Item>
                <Descriptions.Item label="Срок">
                  {order.promised_at ? dayjs(order.promised_at).format("DD.MM.YYYY HH:mm") : "—"}
                </Descriptions.Item>
                <Descriptions.Item label="Мастер">
                  {canAssignTechnician && !readonly ? (
                    <Select
                      allowClear
                      placeholder="Назначить"
                      style={{ minWidth: 200 }}
                      value={order.technician ?? undefined}
                      options={technicians.map((u) => ({
                        value: u.id,
                        label: u.full_name || u.username,
                      }))}
                      loading={assignTechnician.isPending || techniciansQuery.isLoading}
                      onChange={async (value) => {
                        if (value == null) {
                          return;
                        }
                        try {
                          await assignTechnician.mutateAsync({
                            id: order.id,
                            technician: value,
                          });
                          notification.success({ message: "Мастер назначен" });
                        } catch (error) {
                          notification.error({
                            message: getApiErrorDetail(error, "Не удалось назначить"),
                          });
                        }
                      }}
                    />
                  ) : (
                    order.technician_name || "—"
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="Срочность">
                  {ORDER_URGENCY_LABELS[order.urgency] ?? order.urgency}
                </Descriptions.Item>
                <Descriptions.Item label="Неисправность" span={2}>
                  {order.defect_declared}
                </Descriptions.Item>
                <Descriptions.Item label="Комплектность">
                  {order.completeness || "—"}
                </Descriptions.Item>
                <Descriptions.Item label="Внешний вид">{order.appearance || "—"}</Descriptions.Item>
                <Descriptions.Item label="Диагноз" span={2}>
                  {order.diagnosis || "—"}
                </Descriptions.Item>
              </Descriptions>

              {!readonly ? (
                <Form<MetaFormValues>
                  form={metaForm}
                  layout="vertical"
                  style={{ marginTop: 16 }}
                  key={order.id}
                  initialValues={{
                    diagnosis: order.diagnosis,
                    completeness: order.completeness,
                    appearance: order.appearance,
                    urgency: order.urgency,
                    promised_at: order.promised_at
                      ? dayjs(order.promised_at).format("YYYY-MM-DDTHH:mm")
                      : undefined,
                    discount: order.discount,
                    estimate: order.estimate ?? undefined,
                    warranty_days: order.warranty_days,
                  }}
                  onFinish={async (values) => {
                    try {
                      await updateOrder.mutateAsync({
                        id: order.id,
                        diagnosis: values.diagnosis,
                        completeness: values.completeness,
                        appearance: values.appearance,
                        urgency: values.urgency,
                        promised_at: values.promised_at
                          ? dayjs(values.promised_at).toISOString()
                          : null,
                        discount: values.discount,
                        estimate: values.estimate || null,
                        warranty_days: values.warranty_days,
                      });
                      notification.success({ message: "Заказ сохранён" });
                    } catch (error) {
                      applyApiFieldErrors(metaForm, error);
                      notification.error({
                        message: getApiErrorDetail(error, "Не удалось сохранить"),
                      });
                    }
                  }}
                >
                  <Row gutter={16}>
                    <Col xs={24} md={12}>
                      <Form.Item name="diagnosis" label="Диагноз">
                        <Input.TextArea rows={2} />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={12}>
                      <Form.Item name="urgency" label="Срочность">
                        <Select options={ORDER_URGENCY_OPTIONS} />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={12}>
                      <Form.Item name="completeness" label="Комплектность">
                        <Input />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={12}>
                      <Form.Item name="appearance" label="Внешний вид">
                        <Input />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={8}>
                      <Form.Item name="promised_at" label="Срок (локально)">
                        <Input type="datetime-local" />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={8}>
                      <Form.Item name="discount" label="Скидка">
                        <Input />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={8}>
                      <Form.Item name="estimate" label="Оценка">
                        <Input />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Button type="default" htmlType="submit" loading={updateOrder.isPending}>
                    Сохранить реквизиты
                  </Button>
                </Form>
              ) : (
                // Держим form instance подключённым (antd useForm warning).
                <Form form={metaForm} component={false} />
              )}
            </Card>

            <Card
              title="Работы"
              size="small"
              extra={
                readonly ? null : (
                  <Button
                    type="link"
                    onClick={() => {
                      workForm.setFieldsValue({
                        items: [{ quantity: "1", discount: "0.00" }],
                      });
                      setWorkOpen(true);
                    }}
                  >
                    Добавить
                  </Button>
                )
              }
            >
              <Table<OrderWork>
                size="small"
                rowKey="id"
                columns={workColumns}
                dataSource={order.works}
                pagination={false}
                locale={{ emptyText: "Работы не добавлены" }}
              />
            </Card>

            <Card
              title="Запчасти"
              size="small"
              extra={
                readonly ? null : (
                  <Button
                    type="link"
                    onClick={() => {
                      partForm.setFieldsValue({
                        items: [{ quantity: "1" }],
                      });
                      setPartOpen(true);
                    }}
                  >
                    Добавить
                  </Button>
                )
              }
            >
              <Table<OrderPart>
                size="small"
                rowKey="id"
                columns={partColumns}
                dataSource={order.parts}
                pagination={false}
                locale={{ emptyText: "Запчасти не списаны" }}
                rowClassName={(row) => (row.is_consignment ? "order-part-consignment" : "")}
              />
              {order.parts.some((p) => p.is_consignment) ? (
                <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
                  Давальческие позиции справочные: цена 0, в сумму и маржу заказа не входят (BR-11).
                </Typography.Paragraph>
              ) : null}
            </Card>

            <OrderRequirementsPanel order={order} />
            <OrderLoanersPanel order={order} />

            <Tabs
              destroyOnHidden
              items={[
                {
                  key: "diagnostics",
                  label: "Диагностика",
                  children: (
                    <JournalPanel
                      order={order.id}
                      canWrite={
                        !readonly &&
                        hasPermission(PERM_CHANGE_REPAIR_ORDER) &&
                        (role === "admin" || role === "technician")
                      }
                      canAddendum={readonly && role === "admin"}
                    />
                  ),
                },
                {
                  key: "approvals",
                  label: "Согласование",
                  children: (
                    <ApprovalPanel
                      order={order.id}
                      estimate={order.estimate}
                      editable={!readonly && canAssignTechnician}
                    />
                  ),
                },
                {
                  key: "attachments",
                  label: "Фото и документы",
                  children: (
                    <AttachmentPanel
                      order={order.id}
                      editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
                    />
                  ),
                },
                {
                  key: "quality",
                  label: "Испытания",
                  children: (
                    <QualityPanel
                      order={order}
                      canTest={
                        !readonly &&
                        hasPermission(PERM_CHANGE_REPAIR_ORDER) &&
                        (role === "admin" || role === "technician")
                      }
                      admin={role === "admin"}
                    />
                  ),
                },
                {
                  key: "history",
                  label: "История статусов",
                  children: (
                    <Table<OrderStatusChange>
                      size="small"
                      rowKey="id"
                      loading={historyQuery.isFetching}
                      columns={historyColumns}
                      dataSource={historyQuery.data}
                      pagination={false}
                      locale={{ emptyText: "История пуста" }}
                    />
                  ),
                },
              ]}
            />
          </Space>
        </Col>
        <Col xs={24} lg={8}>
          <Space direction="vertical" size="large" style={{ width: "100%" }}>
            <TotalsPanel order={order} canViewCost={canViewCost} />
            <OrderPaymentsPanel order={order} />
          </Space>
        </Col>
      </Row>

      <Modal
        title="Гарантийный возврат"
        open={warrantyOpen}
        onCancel={() => setWarrantyOpen(false)}
        confirmLoading={openWarranty.isPending}
        okText="Открыть гарантию"
        cancelText="Отмена"
        onOk={async () => {
          try {
            const values = await warrantyForm.validateFields();
            const created = await openWarranty.mutateAsync({
              id: order.id,
              defect_declared: values.defect_declared,
              comment: values.comment ?? "",
            });
            setWarrantyOpen(false);
            notification.success({
              message: `Создан заказ ${created.number}`,
            });
            navigate(`/orders/${created.id}`);
          } catch (error) {
            if (error && typeof error === "object" && "errorFields" in error) {
              return;
            }
            notification.error({
              message: getApiErrorDetail(error, "Не удалось открыть гарантийный возврат"),
            });
          }
        }}
      >
        <Typography.Paragraph type="secondary">
          Будет создан новый заказ-наряд. Исходный заказ {order.number} останется выданным.
        </Typography.Paragraph>
        <Form form={warrantyForm} layout="vertical">
          <Form.Item name="defect_declared" label="Неисправность по гарантии">
            <Input.TextArea rows={3} placeholder="Необязательно" />
          </Form.Item>
          <Form.Item name="comment" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={
          transitionTarget
            ? `Переход: ${ORDER_STATUS_LABELS[transitionTarget] ?? transitionTarget}`
            : "Переход статуса"
        }
        open={Boolean(transitionTarget)}
        onCancel={() => {
          setTransitionTarget(null);
          setIssuedWithDebt(false);
        }}
        confirmLoading={transition.isPending}
        okText="Выполнить"
        cancelText="Отмена"
        okButtonProps={{
          disabled:
            (transitionTarget === "issued" && hasPendingLoaner) ||
            (transitionTarget === "issued" &&
              isPositiveMoney(order.debt) &&
              !(canIssueWithDebt && issuedWithDebt && transitionComment.trim())),
        }}
        onOk={async () => {
          if (!transitionTarget) {
            return;
          }
          if (transitionTarget === "issued" && hasPendingLoaner) {
            notification.error({
              message: "Сначала разрешите выдачу подмены (BR-16)",
            });
            return;
          }
          const issuingWithDebt =
            transitionTarget === "issued" &&
            isPositiveMoney(order.debt) &&
            canIssueWithDebt &&
            issuedWithDebt;
          if (issuingWithDebt && !transitionComment.trim()) {
            notification.error({ message: "При выдаче с долгом нужен комментарий (BR-17)" });
            return;
          }
          try {
            const result = await transition.mutateAsync({
              id: order.id,
              to_status: transitionTarget,
              comment: transitionComment,
              issued_with_debt: issuingWithDebt,
            });
            notification.success({ message: "Статус изменён" });
            setTransitionTarget(null);
            setIssuedWithDebt(false);
            if (transitionTarget === "issued") {
              const target = resolveClosureDocumentTarget({
                closureType: result.closure_type,
                orderId: order.id,
                loanerIssues: loanersQuery.data,
              });
              if (target) {
                offerDocumentPrint((args) => openDocument.mutateAsync(args), target);
              }
            }
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сменить статус"),
            });
          }
        }}
      >
        {transitionTarget === "issued" ? (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            {hasPendingLoaner ? (
              <Alert
                type="error"
                showIcon
                message={`Незакрытая подмена (${pendingLoanerCount})`}
                description={
                  <Space direction="vertical" size="small">
                    <Typography.Text>
                      Заказ нельзя выдать, пока открыта выдача подмены (BR-16).
                    </Typography.Text>
                    <Typography.Link
                      href="#order-loaners"
                      onClick={() => {
                        setTransitionTarget(null);
                        setIssuedWithDebt(false);
                      }}
                    >
                      Перейти к блоку «Подмена»
                    </Typography.Link>
                  </Space>
                }
              />
            ) : null}
            <Descriptions column={1} size="small">
              <Descriptions.Item label="Долг по заказу">
                <Typography.Text type={isPositiveMoney(order.debt) ? "danger" : undefined} strong>
                  {formatMoney(order.debt)}
                </Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label="Оплачено">{formatMoney(order.paid)}</Descriptions.Item>
              <Descriptions.Item label="Зачтено залогом">
                {formatMoney(order.deposit_applied)}
              </Descriptions.Item>
            </Descriptions>
            {isPositiveMoney(order.debt) ? (
              canIssueWithDebt ? (
                <Alert
                  type="warning"
                  showIcon
                  message="Есть задолженность. Обычная выдача заблокирована (BR-17)."
                  description={
                    <Space direction="vertical" size="small" style={{ width: "100%" }}>
                      <Typography.Text>
                        Администратор может выдать с долгом — отметьте флаг и укажите обязательный
                        комментарий.
                      </Typography.Text>
                      <Switch
                        checked={issuedWithDebt}
                        onChange={setIssuedWithDebt}
                        checkedChildren="С долгом"
                        unCheckedChildren="Без долга"
                      />
                    </Space>
                  }
                />
              ) : (
                <Alert
                  type="error"
                  showIcon
                  message="Выдача невозможна: по заказу есть долг"
                  description="Погасите долг или обратитесь к администратору с правом выдачи с долгом."
                />
              )
            ) : (
              <Alert type="success" showIcon message="Долг нулевой — выдачу можно выполнить." />
            )}
          </Space>
        ) : (
          <Typography.Paragraph type="secondary">
            Доступны только переходы из ответа API (`available_transitions`, BR-14).
          </Typography.Paragraph>
        )}
        <Input.TextArea
          rows={3}
          style={{ marginTop: 12 }}
          placeholder={
            transitionTarget === "issued" && issuedWithDebt
              ? "Комментарий обязателен при выдаче с долгом"
              : "Комментарий (необязательно)"
          }
          value={transitionComment}
          onChange={(e) => setTransitionComment(e.target.value)}
        />
      </Modal>

      <Modal
        title="Добавить работы"
        open={workOpen}
        onCancel={() => {
          setWorkOpen(false);
          workForm.resetFields();
        }}
        onOk={() => workForm.submit()}
        confirmLoading={addWorks.isPending}
        width={880}
        okText="Добавить"
        cancelText="Отмена"
        forceRender
      >
        <Form<WorksFormValues>
          form={workForm}
          layout="vertical"
          initialValues={{ items: [{ quantity: "1", discount: "0.00" }] }}
          onFinish={async (values) => {
            const items = (values.items ?? [])
              .filter((row) => row.work_type != null && row.quantity)
              .map((row) => ({
                work_type: row.work_type!,
                quantity: String(row.quantity),
                price: row.price || undefined,
                discount: row.discount || "0.00",
                duration_minutes: row.duration_minutes,
              }));
            if (items.length === 0) {
              notification.error({ message: "Добавьте хотя бы одну строку" });
              return;
            }
            try {
              await addWorks.mutateAsync(items);
              notification.success({
                message:
                  items.length === 1 ? "Работа добавлена" : `Добавлено работ: ${items.length}`,
              });
              setWorkOpen(false);
              workForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(workForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить работы"),
              });
            }
          }}
        >
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(150px, 2fr) 70px 95px 95px 80px 36px",
                    gap: 8,
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Вид работ</span>
                  <span>Кол-во</span>
                  <span>Цена</span>
                  <span>Скидка</span>
                  <span>Минуты</span>
                  <span />
                </div>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns: "minmax(150px, 2fr) 70px 95px 95px 80px 36px",
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    <Form.Item
                      name={[field.name, "work_type"]}
                      rules={[{ required: true, message: "Выберите" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Select
                        showSearch
                        optionFilterProp="label"
                        placeholder="Вид работ"
                        options={(workTypesQuery.data?.results ?? []).map((wt) => ({
                          value: wt.id,
                          label: `${wt.name} (${formatMoney(wt.price)})`,
                        }))}
                        onChange={(value) => {
                          const wt = workTypesQuery.data?.results.find((item) => item.id === value);
                          const items = workForm.getFieldValue("items") as WorkRowValues[];
                          if (wt && items[field.name] && !items[field.name]?.price) {
                            workForm.setFieldValue(["items", field.name, "price"], wt.price);
                          }
                        }}
                      />
                    </Form.Item>
                    <Form.Item
                      name={[field.name, "quantity"]}
                      rules={[{ required: true, message: "Кол-во" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input />
                    </Form.Item>
                    <Form.Item name={[field.name, "price"]} style={{ marginBottom: 0 }}>
                      <Input placeholder="из вида" />
                    </Form.Item>
                    <Form.Item name={[field.name, "discount"]} style={{ marginBottom: 0 }}>
                      <Input placeholder="0.00" />
                    </Form.Item>
                    <Form.Item name={[field.name, "duration_minutes"]} style={{ marginBottom: 0 }}>
                      <InputNumber
                        aria-label="Затраченное время, мин"
                        min={0}
                        max={32767}
                        precision={0}
                        style={{ width: "100%" }}
                      />
                    </Form.Item>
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
                <Button
                  type="dashed"
                  icon={<PlusOutlined />}
                  block
                  onClick={() => add({ quantity: "1", discount: "0.00" })}
                >
                  Добавить строку
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Modal>

      <Modal
        title="Списать запчасти"
        open={partOpen}
        onCancel={() => {
          setPartOpen(false);
          partForm.resetFields();
        }}
        onOk={() => partForm.submit()}
        confirmLoading={addParts.isPending}
        width={920}
        okText="Списать"
        cancelText="Отмена"
        forceRender
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Несколько строк одним сохранением. Списание FIFO по номенклатуре на складе сервиса."
        />
        <Form<PartsFormValues>
          form={partForm}
          layout="vertical"
          initialValues={{ items: [{ quantity: "1" }] }}
          onFinish={async (values) => {
            const items = (values.items ?? [])
              .filter((row) => row.part != null && row.warehouse != null && row.quantity)
              .map((row) => ({
                part: row.part!,
                warehouse: row.warehouse!,
                quantity: String(row.quantity),
                price: row.price || undefined,
              }));
            if (items.length === 0) {
              notification.error({ message: "Добавьте хотя бы одну строку" });
              return;
            }
            try {
              await addParts.mutateAsync(items);
              notification.success({
                message:
                  items.length === 1
                    ? "Запчасть списана в заказ"
                    : `Списано позиций: ${items.length}`,
              });
              setPartOpen(false);
              partForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(partForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось списать запчасти"),
              });
            }
          }}
        >
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(180px, 2fr) minmax(160px, 1.5fr) 100px 120px 36px",
                    gap: 8,
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Номенклатура</span>
                  <span>Склад</span>
                  <span>Кол-во</span>
                  <span>Цена</span>
                  <span />
                </div>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns:
                        "minmax(180px, 2fr) minmax(160px, 1.5fr) 100px 120px 36px",
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    <Form.Item
                      name={[field.name, "part"]}
                      rules={[{ required: true, message: "Укажите" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <EntitySelect entity="part" placeholder="Номенклатура" />
                    </Form.Item>
                    <Form.Item
                      name={[field.name, "warehouse"]}
                      rules={[{ required: true, message: "Склад" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <EntitySelect
                        entity="warehouse"
                        params={{ kind: "service_main" }}
                        placeholder="Склад"
                      />
                    </Form.Item>
                    <Form.Item
                      name={[field.name, "quantity"]}
                      rules={[{ required: true, message: "Кол-во" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input />
                    </Form.Item>
                    <Form.Item name={[field.name, "price"]} style={{ marginBottom: 0 }}>
                      <Input placeholder="из партии" />
                    </Form.Item>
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
                <Button
                  type="dashed"
                  icon={<PlusOutlined />}
                  block
                  onClick={() => add({ quantity: "1" })}
                >
                  Добавить строку
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Modal>
      {alternativeLine && order && (
        <UsedAlternativeDialog
          order={order.id}
          board={order.board_revision}
          line={alternativeLine}
          close={() => setAlternativeLine(undefined)}
        />
      )}
    </Space>
  );
}
