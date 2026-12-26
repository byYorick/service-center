import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Card, Form, Input, Modal, Select, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useOrderPayments, usePayOrder, useRefundOrder } from "@/api/hooks/usePayments";
import type { OrderPayment, PaymentKind, PaymentMethod, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { applyApiFieldErrors } from "@/shared/form";
import {
  PAYMENT_KIND_LABELS,
  PAYMENT_KIND_OPTIONS,
  PAYMENT_METHOD_LABELS,
  PAYMENT_METHOD_OPTIONS,
} from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { canPayOrder } from "@/shared/permissions";

type PayFormValues = {
  amount: string;
  method: PaymentMethod;
  kind: "advance" | "final";
  comment?: string;
};

type RefundFormValues = {
  amount: string;
  method: PaymentMethod;
  reason?: string;
};

type Props = {
  order: RepairOrder;
  compact?: boolean;
  onJournal?: () => void;
};

function amountRule(limit: string, message: string) {
  return {
    validator(_: unknown, raw: string) {
      const value = raw?.trim().replace(",", ".");
      if (!value) return Promise.resolve();
      if (!/^\d{1,10}(\.\d{1,2})?$/.test(value) || !new Decimal(value).gt(0))
        return Promise.reject(new Error("Введите сумму больше нуля с точностью до копеек"));
      return new Decimal(value).lte(limit)
        ? Promise.resolve()
        : Promise.reject(new Error(message + formatMoney(limit)));
    },
  };
}

export function OrderPaymentsPanel({ order, compact = false, onJournal }: Props) {
  const { role, permissions } = useAuth();
  const paymentsQuery = useOrderPayments(order.id);
  const payOrder = usePayOrder(order.id);
  const refundOrder = useRefundOrder(order.id);

  const [payOpen, setPayOpen] = useState(false);
  const [refundOpen, setRefundOpen] = useState(false);
  const [payForm] = Form.useForm<PayFormValues>();
  const [refundForm] = Form.useForm<RefundFormValues>();

  const readonly = Boolean(order.is_readonly);
  const showPayActions = canPayOrder(role, permissions);
  // Выданный с долгом заказ остаётся закрытым. Доплата проводится отдельно по кассе.
  const canPay =
    showPayActions && (!readonly || order.issued_with_debt) && isPositiveMoney(order.debt);
  const canRefund = showPayActions && !readonly && isPositiveMoney(order.paid);

  const columns: ColumnsType<OrderPayment> = [
    {
      title: "Когда",
      dataIndex: "created_at",
      key: "created_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Вид",
      dataIndex: "kind",
      key: "kind",
      render: (v: PaymentKind) => PAYMENT_KIND_LABELS[v] ?? v,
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
      title: "Комментарий или причина возврата",
      dataIndex: "comment",
      render: (value: string) => (
        <div style={{ maxWidth: 260, whiteSpace: "normal", overflowWrap: "anywhere" }}>
          {value || "—"}
        </div>
      ),
    },
    {
      title: "Кто",
      dataIndex: "user_name",
      key: "user_name",
      render: (v: string | undefined, row) => v || `#${row.user}`,
    },
  ];

  const controls = (
    <div className="repair-pay-controls">
      {canPay && (
        <Button
          type={
            !compact || order.status === "ready" || !order.available_transitions.length
              ? "primary"
              : "default"
          }
          block={compact}
          size="middle"
          disabled={!canPay || !paymentsQuery.isSuccess || paymentsQuery.isFetching}
          onClick={() => {
            payForm.setFieldsValue({
              amount: order.debt,
              method: "cash",
              kind: "final",
              comment: undefined,
            });
            setPayOpen(true);
          }}
        >
          Принять оплату
        </Button>
      )}
      {canRefund && !compact && (
        <Button
          size="middle"
          disabled={!canRefund || !paymentsQuery.isSuccess || paymentsQuery.isFetching}
          onClick={() => {
            refundForm.setFieldsValue({
              amount: order.paid,
              method: "cash",
              reason: undefined,
            });
            setRefundOpen(true);
          }}
        >
          Возврат
        </Button>
      )}

      {compact && (
        <Button type="link" onClick={onJournal}>
          Платежи{canRefund ? " и возвраты" : ""}
        </Button>
      )}
    </div>
  );
  return (
    <>
      {compact ? (
        <>
          {paymentsQuery.isError && (
            <Alert type="error" message="Не удалось загрузить журнал оплат" />
          )}
          {controls}
        </>
      ) : (
        <Card size="small" title="Платежи" extra={controls}>
          {paymentsQuery.isError && (
            <Alert type="error" message="Не удалось загрузить журнал оплат" />
          )}
          <Table<OrderPayment>
            size="small"
            rowKey="id"
            loading={paymentsQuery.isFetching}
            columns={columns}
            dataSource={paymentsQuery.data}
            pagination={{ pageSize: 10, hideOnSinglePage: true, showSizeChanger: false }}
            locale={{ emptyText: "Платежей пока нет" }}
          />
          <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
            Суммы учитывают проведённые платежи и возвраты.
          </Typography.Paragraph>
        </Card>
      )}

      <Modal
        title="Принять оплату"
        open={payOpen}
        onCancel={() => {
          if (payOrder.isPending) return;
          setPayOpen(false);
          payForm.resetFields();
        }}
        onOk={() => payForm.submit()}
        confirmLoading={payOrder.isPending}
        destroyOnHidden
        okText="Принять"
        cancelText="Отмена"
      >
        <Typography.Paragraph type="secondary">
          Заказ {order.number} · {order.client_name}
          <br />К оплате <strong>{formatMoney(order.debt)}</strong>. Можно принять часть суммы.
        </Typography.Paragraph>
        <Form<PayFormValues>
          form={payForm}
          name="orderPayment"
          layout="vertical"
          onFinish={async (values) => {
            try {
              await payOrder.mutateAsync({
                amount: values.amount.trim().replace(",", "."),
                method: values.method,
                kind: values.kind,
                comment: values.comment ?? "",
              });
              notification.success({ message: "Оплата принята" });
              setPayOpen(false);
              payForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(payForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось принять оплату"),
              });
            }
          }}
        >
          <Form.Item
            name="amount"
            label="Сумма"
            rules={[
              { required: true, message: "Укажите сумму" },
              amountRule(order.debt, "К оплате не больше "),
            ]}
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
          <Form.Item name="kind" label="Вид" rules={[{ required: true, message: "Выберите вид" }]}>
            <Select disabled={readonly} options={PAYMENT_KIND_OPTIONS} />
          </Form.Item>
          <Form.Item name="comment" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Возврат клиенту"
        open={refundOpen}
        onCancel={() => {
          if (refundOrder.isPending) return;
          setRefundOpen(false);
          refundForm.resetFields();
        }}
        onOk={() => refundForm.submit()}
        confirmLoading={refundOrder.isPending}
        destroyOnHidden
        okText="Вернуть"
        cancelText="Отмена"
        okButtonProps={{ danger: true }}
      >
        <Typography.Paragraph type="secondary">
          Можно вернуть до <strong>{formatMoney(order.paid)}</strong>.
        </Typography.Paragraph>
        <Form<RefundFormValues>
          form={refundForm}
          name="orderRefund"
          layout="vertical"
          onFinish={async (values) => {
            try {
              await refundOrder.mutateAsync({
                amount: values.amount.trim().replace(",", "."),
                method: values.method,
                reason: values.reason?.trim() ?? "",
              });
              notification.success({ message: "Возврат оформлен" });
              setRefundOpen(false);
              refundForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(refundForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось оформить возврат"),
              });
            }
          }}
        >
          <Form.Item
            name="amount"
            label="Сумма"
            rules={[
              { required: true, message: "Укажите сумму" },
              amountRule(order.paid, "К возврату не больше "),
            ]}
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
          <Form.Item name="reason" label="Причина">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
