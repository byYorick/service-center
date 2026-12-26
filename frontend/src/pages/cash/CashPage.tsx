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
import { DateRangeFilter, DataTable, useDataTableParams } from "@/components/DataTable";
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

  const { params, apiParams, resetFilters, setPage, setOrdering, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useCashTransactions(apiParams);
  const createManual = useCreateCashManual();
  const reverseCash = useReverseCash();

  const totalsPeriod = {
    date_from: params.filters.date_from || undefined,
    date_to: params.filters.date_to || undefined,
  };
  const dates = new URLSearchParams();
  if (totalsPeriod.date_from) dates.set("date_from", totalsPeriod.date_from);
  if (totalsPeriod.date_to) dates.set("date_to", totalsPeriod.date_to);
  const shiftLink = "/reports/cash-shift" + (dates.size ? "?" + dates.toString() : "");
  const totalsTitle =
    totalsPeriod.date_from || totalsPeriod.date_to
      ? "Итоги кассы за выбранный период"
      : "Итоги кассы за сегодня";
  const totalsQuery = useCashShiftReport(totalsPeriod);

  const [manualOpen, setManualOpen] = useState(false);
  const [original, setOriginal] = useState<CashTransaction | null>(null);
  const reverseId = original?.id;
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
        row.reversed_by_id != null ? (
          <Typography.Text type="secondary">
            Отменено операцией №{row.reversed_by_id}
          </Typography.Text>
        ) : canReverse &&
          (row.kind === "other_in" || row.kind === "other_out") &&
          !row.reverses_id ? (
          <Button type="link" size="small" danger onClick={() => setOriginal(row)}>
            Сторно
          </Button>
        ) : row.reverses_id != null ? (
          <Typography.Text type="secondary">Сторно №{row.reverses_id}</Typography.Text>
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
          <Link to={shiftLink}>Отчёт за смену</Link>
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

      {totalsQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(totalsQuery.error, "Не удалось получить итоги кассы")}
        />
      ) : totalsQuery.data ? (
        <Card size="small" title={totalsTitle}>
          <Row gutter={[16, 16]}>
            <Col xs={12} md={6}>
              <Statistic title="Выручка" value={formatMoney(totalsQuery.data.revenue)} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="Залоги на конец периода"
                value={formatMoney(totalsQuery.data.deposits_on_hand)}
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Расходы" value={formatMoney(totalsQuery.data.expenses)} />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="Изменение баланса" value={formatMoney(totalsQuery.data.balance)} />
            </Col>
          </Row>
          <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
            Итоги учитывают все операции за период. Фильтры вида, способа и направления действуют
            только на журнал. Подробнее в <Link to={shiftLink}>отчёте за смену</Link>.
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
            <DateRangeFilter filters={params.filters} setFilter={setFilter} />
            <Button onClick={resetFilters}>Сбросить</Button>
          </Space>
        }
      />

      <Typography.Text type="secondary">
        Для исправления ручной операции используйте сторно. Операции по документу исправляются в
        самом документе.
      </Typography.Text>

      <Modal
        title="Ручной приход / расход"
        open={manualOpen}
        onCancel={() => {
          if (createManual.isPending) return;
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
          message="Администратор может оформить прочий приход или расход."
        />
        <Form<ManualFormValues>
          form={manualForm}
          layout="vertical"
          onFinish={async (values) => {
            if (createManual.isPending) return;
            const payload: CashManualWrite = {
              direction: values.direction,
              kind: values.direction === "in" ? "other_in" : "other_out",
              amount: values.amount.trim().replace(",", "."),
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
            <Input inputMode="decimal" placeholder="0.00" />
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
            rules={[{ required: true, whitespace: true, message: "Укажите основание" }]}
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
          if (reverseCash.isPending) return;
          setOriginal(null);
          setReverseReason("");
        }}
        confirmLoading={reverseCash.isPending}
        okText="Сторнировать"
        cancelText="Отмена"
        okButtonProps={{ danger: true }}
        onOk={async () => {
          if (reverseId == null || reverseCash.isPending) {
            return;
          }
          try {
            await reverseCash.mutateAsync({
              id: reverseId,
              reason: reverseReason.trim(),
            });
            notification.success({ message: "Обратная проводка создана" });
            setOriginal(null);
            setReverseReason("");
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сторнировать"),
            });
          }
        }}
      >
        <Typography.Paragraph type="secondary">
          В журнале появится обратная операция со ссылкой на исходную.
        </Typography.Paragraph>
        {original && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message={`${CASH_DIRECTION_LABELS[original.direction === "in" ? "out" : "in"]} · ${formatMoney(original.amount)} · ${PAYMENT_METHOD_LABELS[original.method]}`}
            description={`Основание исходной операции — ${original.comment}`}
          />
        )}
        <Input.TextArea
          aria-label="Причина сторно"
          rows={3}
          placeholder="Причина (необязательно)"
          value={reverseReason}
          onChange={(e) => setReverseReason(e.target.value)}
        />
      </Modal>
    </Space>
  );
}
