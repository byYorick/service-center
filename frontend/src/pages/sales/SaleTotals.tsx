import { Card, Descriptions, Form, Select, Typography } from "antd";
import type { PaymentMethod, Sale } from "@/api/types";
import { PAYMENT_METHOD_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";

export function SaleTotals({
  sale,
  canViewCost,
  paymentMethod,
  onPaymentMethodChange,
  showPayment,
}: {
  sale: Sale;
  canViewCost: boolean;
  paymentMethod: PaymentMethod;
  onPaymentMethodChange: (method: PaymentMethod) => void;
  showPayment: boolean;
}) {
  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Позиций">{sale.items.length}</Descriptions.Item>
        {sale.items_total != null ? (
          <Descriptions.Item label="Сумма позиций">
            {formatMoney(sale.items_total)}
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Скидка">{formatMoney(sale.discount)}</Descriptions.Item>
        <Descriptions.Item label={sale.status === "draft" ? "К оплате" : "Сумма продажи"}>
          <Typography.Text strong style={{ fontSize: 18 }}>
            {formatMoney(sale.total)}
          </Typography.Text>
        </Descriptions.Item>
        {canViewCost ? (
          <>
            <Descriptions.Item label="Себестоимость">
              {sale.cost_total != null ? formatMoney(sale.cost_total) : "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Маржа">
              {sale.margin != null ? formatMoney(sale.margin) : "—"}
            </Descriptions.Item>
          </>
        ) : null}
        {sale.status !== "draft" ? (
          <Descriptions.Item label="Оплачено за вычетом возвратов">
            {formatMoney(sale.paid)}
          </Descriptions.Item>
        ) : null}
        {sale.returns.length > 0 ? (
          <Descriptions.Item label="Возвращено">{formatMoney(sale.refunded)}</Descriptions.Item>
        ) : null}
      </Descriptions>
      {showPayment ? (
        <Form.Item label="Способ оплаты" style={{ marginTop: 12, marginBottom: 0 }}>
          <Select
            value={paymentMethod}
            options={PAYMENT_METHOD_OPTIONS}
            onChange={onPaymentMethodChange}
            style={{ width: "100%" }}
          />
        </Form.Item>
      ) : null}
    </Card>
  );
}
