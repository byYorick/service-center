import {
  Alert,
  Button,
  Card,
  Col,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useCashShiftReport,
  useCashTransactions,
  useCreateCashManual,
  useReverseCash,
} from "@/api/hooks/useCash";
import type {
  CashDirection,
  CashKind,
  CashManualWrite,
  CashTransaction,
  PaymentMethod,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { applyApiFieldErrors } from "@/shared/form";
import {
  CASH_DIRECTION_LABELS,
  CASH_DIRECTION_OPTIONS,
  CASH_KIND_LABELS,
  CASH_KIND_OPTIONS,
  PAYMENT_METHOD_LABELS,
  PAYMENT_METHOD_OPTIONS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_VOID_DOCUMENT } from "@/shared/permissions";

const FILTER_KEYS = ["id", "kind", "method", "direction", "date_from", "date_to"];

function todayIso(): string {
  return dayjs().format("YYYY-MM-DD");
}

type ManualFormValues = {
  direction: CashDirection;
  amount: string;
  method: PaymentMethod;
  comment: string;
  document_ref?: string;
};

export function CashPage() {
  const { role, hasPermission } = useAuth();
  const isAdmin = role === "admin";
  const canReverse = isAdmin || hasPermission(PERM_VOID_DOCUMENT);

  const { params, apiParams, setPage, setOrdering, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useCashTransactions(apiParams);
  const createManual = useCreateCashManual();
  const reverseCash = useReverseCash();

  const totalsPeriod = {
    date_from: params.filters.date_from || todayIso(),
    date_to: params.filters.date_to || todayIso(),
  };
  const totalsQuery = useCashShiftReport(totalsPeriod);

  const [manualOpen, setManualOpen] = useState(false);
  const [reverseId, setReverseId] = useState<number | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const [manualForm] = Form.useForm<ManualFormValues>();

  const columns: ColumnsType<CashTransaction> = [
    {
      title: "Когда",
      dataIndex: "created_at",
      key: "created_at",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Направление",
      dataIndex: "direction",
      key: "direction",
      render: (v: CashDirection) => (
        <Tag color={v === "in" ? "success" : "error"}>{CASH_DIRECTION_LABELS[v] ?? v}</Tag>
      ),
    },
    {
      title: "Вид",
      dataIndex: "kind",
      key: "kind",
      render: (v: CashKind) => CASH_KIND_LABELS[v] ?? v,
    },
    {
      title: "Способ",
      dataIndex: "method",
      key: "method",
      render: (v: PaymentMethod) => PAYMENT_METHOD_LABELS[v] ?? v,
    },
    {
      title: "Сумма",
      dataIndex: "amount",
      key: "amount",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Документ",
      dataIndex: "document_ref",
      key: "document_ref",
      ellipsis: true,
    },
    {
      title: "Кто",
      dataIndex: "user_name",
      key: "user_name",
      render: (v: string | undefined, row) => v || `#${row.user}`,
      ellipsis: true,
    },
    {
      title: "Комментарий",
      dataIndex: "comment",
      key: "comment",
      ellipsis: true,
    },
    {
      title: "",
      key: "actions",
      width: 120,
      render: (_, row) =>
        canReverse && (row.kind === "other_in" || row.kind === "other_out") && !row.reverses_id ? (
          <Button type="link" size="small" danger onClick={() => setReverseId(row.id)}>
            Сторно
          </Button>
        ) : row.reverses_id != null ? (
          <Typography.Text type="secondary">← #{row.reverses_id}</Typography.Text>
        ) : null,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Касса
        </Typography.Title>
        <Space wrap>
          <Link to="/reports/cash-shift">Отчёт за смену</Link>
          {isAdmin ? (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                manualForm.setFieldsValue({
                  direction: "in",
                  method: "cash",
                  amount: undefined,
                  comment: undefined,
                  document_ref: undefined,
                });
                setManualOpen(true);
              }}
            >
              Ручная операция
            </Button>
          ) : null}
        </Space>
      </Space>

      {totalsQuery.data ? (
        <Card size="small" title="Итоги за период (с сервера, BR-28/29)">
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Statistic title="Выручка" value={formatMoney(totalsQuery.data.revenue)} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="Залоги на руках"
                value={formatMoney(totalsQuery.data.deposits_on_hand)}
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Расходы" value={formatMoney(totalsQuery.data.expenses)} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Баланс кассы" value={formatMoney(totalsQuery.data.balance)} />
            </Col>
          </Row>
          <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
            Выручка не включает залоги. Подробнее — в{" "}
            <Link to="/reports/cash-shift">отчёте за смену</Link>.
          </Typography.Paragraph>
        </Card>
      ) : null}

      <DataTable<CashTransaction>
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
        emptyText="Нет кассовых операций"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            {params.filters.id ? (
              <Tag closable onClose={() => setFilter("id", null)}>
                Операция №{params.filters.id}
              </Tag>
            ) : null}
            <Select
              allowClear
              placeholder="Вид"
              style={{ width: 200 }}
              value={params.filters.kind}
              options={CASH_KIND_OPTIONS}
              onChange={(v) => setFilter("kind", v ?? null)}
            />
            <Select
              allowClear
              placeholder="Способ"
              style={{ width: 160 }}
              value={params.filters.method}
              options={PAYMENT_METHOD_OPTIONS}
              onChange={(v) => setFilter("method", v ?? null)}
            />
            <Select
              allowClear
              placeholder="Направление"
              style={{ width: 140 }}
              value={params.filters.direction}
              options={CASH_DIRECTION_OPTIONS}
              onChange={(v) => setFilter("direction", v ?? null)}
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

      <Typography.Text type="secondary">
        Проведённые операции не редактируются: исправление — обратной проводкой (BR-33).
      </Typography.Text>

      <Modal
        title="Ручной приход / расход"
        open={manualOpen}
        onCancel={() => {
          setManualOpen(false);
          manualForm.resetFields();
        }}
        onOk={() => manualForm.submit()}
        confirmLoading={createManual.isPending}
        destroyOnHidden
        okText="Провести"
        cancelText="Отмена"
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="Только прочий приход и расход (other_in / other_out). Доступно администратору."
        />
        <Form<ManualFormValues>
          form={manualForm}
          layout="vertical"
          onFinish={async (values) => {
            const payload: CashManualWrite = {
              direction: values.direction,
              kind: values.direction === "in" ? "other_in" : "other_out",
              amount: values.amount,
              method: values.method,
              comment: values.comment,
              document_ref: values.document_ref ?? "",
            };
            try {
              await createManual.mutateAsync(payload);
              notification.success({ message: "Операция проведена" });
              setManualOpen(false);
              manualForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(manualForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось провести операцию"),
              });
            }
          }}
        >
          <Form.Item
            name="direction"
            label="Направление"
            rules={[{ required: true, message: "Выберите направление" }]}
          >
            <Select options={CASH_DIRECTION_OPTIONS} />
          </Form.Item>
          <Form.Item
            name="amount"
            label="Сумма"
            rules={[{ required: true, message: "Укажите сумму" }]}
          >
            <Input placeholder="0.00" />
          </Form.Item>
          <Form.Item
            name="method"
            label="Способ"
            rules={[{ required: true, message: "Выберите способ" }]}
          >
            <Select options={PAYMENT_METHOD_OPTIONS} />
          </Form.Item>
          <Form.Item
            name="comment"
            label="Основание"
            rules={[{ required: true, message: "Укажите основание" }]}
          >
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="document_ref" label="Ссылка на документ">
            <Input placeholder="Необязательно" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={reverseId != null ? `Сторно операции #${reverseId}` : "Сторно"}
        open={reverseId != null}
        onCancel={() => {
          setReverseId(null);
          setReverseReason("");
        }}
        confirmLoading={reverseCash.isPending}
        okText="Сторнировать"
        cancelText="Отмена"
        okButtonProps={{ danger: true }}
        onOk={async () => {
          if (reverseId == null) {
            return;
          }
          try {
            await reverseCash.mutateAsync({
              id: reverseId,
              reason: reverseReason ?? "",
            });
            notification.success({ message: "Обратная проводка создана" });
            setReverseId(null);
            setReverseReason("");
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сторнировать"),
            });
          }
        }}
      >
        <Typography.Paragraph type="secondary">
          Исходная операция не меняется: создаётся новая с ссылкой reverses_id (BR-33).
        </Typography.Paragraph>
        <Input.TextArea
          rows={3}
          placeholder="Причина (необязательно)"
          value={reverseReason}
          onChange={(e) => setReverseReason(e.target.value)}
        />
      </Modal>
    </Space>
  );
}
