import {
  Button,
  Card,
  Descriptions,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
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
};

export function OrderPaymentsPanel({ order }: Props) {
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
  const canPay = showPayActions && !readonly && isPositiveMoney(order.debt);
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
      title: "Кто",
      dataIndex: "user_name",
      key: "user_name",
      render: (v: string | undefined, row) => v || `#${row.user}`,
    },
  ];

  return (
    <>
      <Card
        title="Оплаты"
        size="small"
        extra={
          showPayActions ? (
            <Space>
              <Button
                type="primary"
                size="small"
                disabled={!canPay}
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
              <Button
                size="small"
                disabled={!canRefund}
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
            </Space>
          ) : null
        }
      >
        <Descriptions column={1} size="small" style={{ marginBottom: 12 }}>
          <Descriptions.Item label="Оплачено">
            <Typography.Text strong>{formatMoney(order.paid)}</Typography.Text>
          </Descriptions.Item>
          <Descriptions.Item label="Зачтено залогом">
            {formatMoney(order.deposit_applied)}
          </Descriptions.Item>
          <Descriptions.Item label="Долг">
            <Typography.Text type={isPositiveMoney(order.debt) ? "danger" : undefined} strong>
              {formatMoney(order.debt)}
            </Typography.Text>
          </Descriptions.Item>
        </Descriptions>

        <Table<OrderPayment>
          size="small"
          rowKey="id"
          loading={paymentsQuery.isFetching}
          columns={columns}
          dataSource={paymentsQuery.data}
          pagination={false}
          locale={{ emptyText: "Платежей пока нет" }}
        />
        <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
          Суммы и долг — с сервера (BR-19), без пересчёта в браузере.
        </Typography.Paragraph>
      </Card>

      <Modal
        title="Принять оплату"
        open={payOpen}
        onCancel={() => {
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
          Долг по заказу: {formatMoney(order.debt)}. Сверх суммы заказа сервер отклонит (BR-31).
        </Typography.Paragraph>
        <Form<PayFormValues>
          form={payForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await payOrder.mutateAsync({
                amount: values.amount,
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
          <Form.Item name="kind" label="Вид" rules={[{ required: true, message: "Выберите вид" }]}>
            <Select options={PAYMENT_KIND_OPTIONS} />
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
          Оплачено: {formatMoney(order.paid)}. Возврат не больше оплаченного (BR-31).
        </Typography.Paragraph>
        <Form<RefundFormValues>
          form={refundForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await refundOrder.mutateAsync({
                amount: values.amount,
                method: values.method,
                reason: values.reason ?? "",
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
          <Form.Item name="reason" label="Причина">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
