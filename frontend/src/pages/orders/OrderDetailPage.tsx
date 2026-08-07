import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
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
  notification,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  offerDocumentPrint,
  resolveClosureDocumentTarget,
  useOpenDocument,
} from "@/api/hooks/useDocuments";
import { useOrderLoaners, usePendingLoanerWarning } from "@/api/hooks/useLoaners";
import {
  useAddOrderPart,
  useAddOrderWork,
  useAssignTechnician,
  useOpenWarrantyReturn,
  useOrder,
  useOrderHistory,
  useRemoveOrderPart,
  useRemoveOrderWork,
  useTransitionOrder,
  useUpdateOrder,
} from "@/api/hooks/useOrders";
import { useUsers } from "@/api/hooks/useUsers";
import { useWorkTypes } from "@/api/hooks/useWorkTypes";
import type {
  OrderPart,
  OrderStatus,
  OrderStatusChange,
  OrderUrgency,
  OrderWork,
  RepairOrder,
} from "@/api/types";
import { asRole } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { applyApiFieldErrors } from "@/shared/form";
import { ORDER_STATUS_LABELS, ORDER_URGENCY_LABELS, ORDER_URGENCY_OPTIONS } from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PERM_CLOSE_ORDER_WITH_DEBT, PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { OrderLoanersPanel } from "./OrderLoanersPanel";
import { OrderPaymentsPanel } from "./OrderPaymentsPanel";

type WorkFormValues = {
  work_type: number;
  quantity: string;
  price?: string;
  discount?: string;
};

type PartFormValues = {
  part_id: number;
  warehouse: number;
  quantity: string;
  price?: string;
  /** Списание давальческой из зоны consignment (BR-11). */
  is_consignment?: boolean;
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

  const { hasPermission, role } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canAssignTechnician = role === "admin" || role === "receptionist";
  const canOpenWarranty = role === "admin" || role === "receptionist";
  const canIssueWithDebt = hasPermission(PERM_CLOSE_ORDER_WITH_DEBT);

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
  const addWork = useAddOrderWork(validId ?? 0);
  const removeWork = useRemoveOrderWork(validId ?? 0);
  const addPart = useAddOrderPart(validId ?? 0);
  const removePart = useRemoveOrderPart(validId ?? 0);

  const workTypesQuery = useWorkTypes({ is_active: true, page_size: 200 });
  const usersQuery = useUsers({ enabled: canAssignTechnician });
  const technicians = useMemo(
    () => (usersQuery.data?.results ?? []).filter((u) => asRole(u.role) === "technician"),
    [usersQuery.data?.results],
  );

  const [transitionTarget, setTransitionTarget] = useState<OrderStatus | null>(null);
  const [transitionComment, setTransitionComment] = useState("");
  const [issuedWithDebt, setIssuedWithDebt] = useState(false);
  const [warrantyOpen, setWarrantyOpen] = useState(false);
  const [workOpen, setWorkOpen] = useState(false);
  const [partOpen, setPartOpen] = useState(false);
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);
  const [workForm] = Form.useForm<WorkFormValues>();
  const [partForm] = Form.useForm<PartFormValues>();
  const [metaForm] = Form.useForm<MetaFormValues>();
  const [warrantyForm] = Form.useForm<WarrantyFormValues>();

  const partId = Form.useWatch("part_id", partForm) as number | undefined;
  const warehouseId = Form.useWatch("warehouse", partForm) as number | undefined;
  const partQty = Form.useWatch("quantity", partForm) as string | undefined;
  const isConsignmentPart = Boolean(Form.useWatch("is_consignment", partForm));

  const order = orderQuery.data;
  const readonly = Boolean(order?.is_readonly);

  const workColumns: ColumnsType<OrderWork> = [
    { title: "Работа", dataIndex: "work_type_name", key: "work_type_name" },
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
        readonly ? null : (
          <Popconfirm
            title="Вернуть запчасть на склад?"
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
              type="primary"
              onClick={() => {
                setTransitionTarget(toStatus);
                setTransitionComment("");
                setIssuedWithDebt(false);
              }}
            >
              {ORDER_STATUS_LABELS[toStatus] ?? toStatus}
            </Button>
          ))}
        </Space>
      </Space>

      <Row gutter={[24, 24]}>
        <Col xs={24} lg={16}>
          <Space direction="vertical" size="large" style={{ width: "100%" }}>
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
                      loading={assignTechnician.isPending}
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
              ) : null}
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
                        quantity: "1",
                        discount: "0.00",
                        price: undefined,
                        work_type: undefined,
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
                      partForm.resetFields();
                      setAllocations([]);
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

            <OrderLoanersPanel order={order} />

            <Tabs
              items={[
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
          <Form.Item
            name="defect_declared"
            label="Неисправность по гарантии"
            rules={[{ required: true, message: "Укажите неисправность" }]}
          >
            <Input.TextArea rows={3} />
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
        title="Добавить работу"
        open={workOpen}
        onCancel={() => {
          setWorkOpen(false);
          workForm.resetFields();
        }}
        onOk={() => workForm.submit()}
        confirmLoading={addWork.isPending}
        destroyOnClose
        okText="Добавить"
        cancelText="Отмена"
      >
        <Form<WorkFormValues>
          form={workForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await addWork.mutateAsync({
                work_type: values.work_type,
                quantity: values.quantity,
                price: values.price || undefined,
                discount: values.discount || "0.00",
              });
              notification.success({ message: "Работа добавлена" });
              setWorkOpen(false);
              workForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(workForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить работу"),
              });
            }
          }}
        >
          <Form.Item
            name="work_type"
            label="Вид работ"
            rules={[{ required: true, message: "Выберите вид работ" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              options={(workTypesQuery.data?.results ?? []).map((wt) => ({
                value: wt.id,
                label: `${wt.name} (${formatMoney(wt.price)})`,
              }))}
              onChange={(value) => {
                const wt = workTypesQuery.data?.results.find((item) => item.id === value);
                if (wt && !workForm.getFieldValue("price")) {
                  workForm.setFieldValue("price", wt.price);
                }
              }}
            />
          </Form.Item>
          <Form.Item
            name="quantity"
            label="Количество"
            rules={[{ required: true, message: "Укажите количество" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="price" label="Цена (пусто — из вида работ)">
            <Input />
          </Form.Item>
          <Form.Item name="discount" label="Скидка">
            <Input />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Списать запчасть"
        open={partOpen}
        onCancel={() => {
          setPartOpen(false);
          partForm.resetFields();
          setAllocations([]);
        }}
        onOk={() => partForm.submit()}
        confirmLoading={addPart.isPending}
        destroyOnClose
        width={720}
        okText="Списать"
        cancelText="Отмена"
      >
        <Form<PartFormValues>
          form={partForm}
          layout="vertical"
          initialValues={{ is_consignment: false }}
          onFinish={async (values) => {
            if (allocations.length === 0) {
              notification.error({ message: "Выберите партии через LotPicker" });
              return;
            }
            try {
              // Явные партии из LotPicker (тот же компонент, что в списании склада).
              for (const row of allocations) {
                await addPart.mutateAsync({
                  lot: row.lot_id,
                  quantity: row.quantity,
                  warehouse: values.warehouse,
                  // Давальческие: сервер принудительно обнуляет цену (BR-11).
                  price: values.is_consignment ? "0.00" : values.price || undefined,
                });
              }
              notification.success({
                message: values.is_consignment
                  ? "Давальческая запчасть списана в заказ"
                  : "Запчасть списана в заказ",
              });
              setPartOpen(false);
              partForm.resetFields();
              setAllocations([]);
            } catch (error) {
              applyApiFieldErrors(partForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось списать запчасть"),
              });
            }
          }}
        >
          <Form.Item
            name="is_consignment"
            label="Давальческая деталь клиента"
            valuePropName="checked"
          >
            <Switch
              onChange={(checked) => {
                setAllocations([]);
                if (checked) {
                  partForm.setFieldsValue({ price: "0.00", warehouse: undefined });
                } else {
                  partForm.setFieldsValue({ price: undefined, warehouse: undefined });
                }
              }}
            />
          </Form.Item>
          {isConsignmentPart ? (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 16 }}
              message="Списание из зоны давальческих. Цена и себестоимость будут 0, позиция не войдёт в сумму заказа."
            />
          ) : null}
          <Form.Item
            name="part_id"
            label="Номенклатура"
            rules={[{ required: true, message: "Укажите номенклатуру" }]}
          >
            <EntitySelect entity="part" />
          </Form.Item>
          <Form.Item
            name="warehouse"
            label="Склад"
            rules={[{ required: true, message: "Укажите склад" }]}
          >
            <EntitySelect
              entity="warehouse"
              params={{
                kind: isConsignmentPart ? "consignment_zone" : "service_main",
              }}
            />
          </Form.Item>
          <Form.Item
            name="quantity"
            label="Количество"
            rules={[{ required: true, message: "Укажите количество" }]}
          >
            <Input placeholder="0" />
          </Form.Item>
          <Form.Item
            name="price"
            label={
              isConsignmentPart
                ? "Цена (давальческая — всегда 0)"
                : "Цена продажи (пусто — из партии/номенклатуры)"
            }
          >
            <Input disabled={isConsignmentPart} />
          </Form.Item>
          <Form.Item label="Партии">
            <LotPicker
              partId={partId ?? null}
              warehouseId={warehouseId ?? null}
              quantity={partQty ?? ""}
              ownerId={isConsignmentPart ? order.client : null}
              onChange={setAllocations}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
