import dayjs from "dayjs";
import { Alert, Button, Space } from "antd";
import { useOrderPayments } from "@/api/hooks/usePayments";
import type { OrderListItem } from "@/api/types";
import { formatMoney } from "@/shared/money";
import { OrderLink } from "./OrderLink";

export function PaymentReview({
  row,
  confirm,
}: {
  row: OrderListItem;
  confirm: () => Promise<void>;
}) {
  const journal = useOrderPayments(row.id);
  return (
    <Alert
      type="warning"
      showIcon
      message={`Сверьте оплату заказа ${row.number}`}
      description={
        <Space direction="vertical">
          <OrderLink to={`/orders/${row.id}?tab=payment`}>Открыть журнал оплат</OrderLink>
          {journal.isError ? (
            <Button onClick={() => void journal.refetch()}>Повторить загрузку оплат</Button>
          ) : (
            <>
              {journal.data?.slice(0, 5).map((payment) => (
                <span key={payment.id}>
                  {dayjs(payment.created_at).format("DD.MM.YYYY HH:mm")} ·{" "}
                  {formatMoney(payment.amount)} · {payment.user_name}
                </span>
              ))}
              <span>
                Остаток долга {formatMoney(row.debt)}. Проверьте платежи перед повторной отправкой.
              </span>
              <Button
                loading={journal.isFetching}
                disabled={!journal.isSuccess}
                onClick={() => void confirm()}
              >
                Платежи сверены, обновить долг
              </Button>
            </>
          )}
        </Space>
      }
    />
  );
}
