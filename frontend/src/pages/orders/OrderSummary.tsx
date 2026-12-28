import { Card, Button } from "antd";
import type { RepairOrder } from "@/api/types";
import { formatMoney, isPositiveMoney } from "@/shared/money";

export function OrderSummary({
  order,
  canViewCost,
  onPayments,
}: {
  order: RepairOrder;
  canViewCost: boolean;
  onPayments: () => void;
}) {
  const debt = isPositiveMoney(order.debt);
  const negative = order.debt.startsWith("-");
  return (
    <Card size="small" title="Стоимость заказа">
      <dl className="repair-money">
        {order.estimate != null && (
          <div>
            <dt>Смета</dt>
            <dd>{formatMoney(order.estimate)}</dd>
          </div>
        )}
        {isPositiveMoney(order.works_total) && (
          <div>
            <dt>Работы</dt>
            <dd>{formatMoney(order.works_total)}</dd>
          </div>
        )}
        {isPositiveMoney(order.parts_total) && (
          <div>
            <dt>Запчасти</dt>
            <dd>{formatMoney(order.parts_total)}</dd>
          </div>
        )}
        {isPositiveMoney(order.loaner_total) && (
          <div>
            <dt>Подмена</dt>
            <dd>{formatMoney(order.loaner_total)}</dd>
          </div>
        )}
        {isPositiveMoney(order.discount) && (
          <div>
            <dt>Скидка</dt>
            <dd>−{formatMoney(order.discount)}</dd>
          </div>
        )}

        <div>
          <dt>Итого</dt>
          <dd>{formatMoney(order.total)}</dd>
        </div>
        <div>
          <dt>Оплата за вычетом возвратов</dt>
          <dd>{formatMoney(order.paid)}</dd>
        </div>

        {isPositiveMoney(order.deposit_applied) && (
          <div>
            <dt>Зачтено залогом</dt>
            <dd>{formatMoney(order.deposit_applied)}</dd>
          </div>
        )}
        <div className="repair-due" data-settled={!debt && !negative}>
          <dt>
            {negative ? "Проверить расчёты" : debt && order.issued_with_debt ? "Долг" : "К оплате"}
          </dt>
          <dd>{formatMoney(order.debt)}</dd>
        </div>
      </dl>
      <Button type="link" onClick={onPayments}>
        Платежи и возвраты
      </Button>
      {canViewCost && (
        <details className="repair-margin">
          <summary>Себестоимость и маржа</summary>
          <dl className="repair-money">
            <div>
              <dt>Себестоимость</dt>
              <dd>{order.cost_total == null ? "Нет данных" : formatMoney(order.cost_total)}</dd>
            </div>

            <div>
              <dt>Валовая маржа</dt>
              <dd className={order.margin?.startsWith("-") ? "late" : undefined}>
                {order.margin == null ? "Нет данных" : formatMoney(order.margin)}
              </dd>
            </div>
          </dl>
        </details>
      )}
    </Card>
  );
}
