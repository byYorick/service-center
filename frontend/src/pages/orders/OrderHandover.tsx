import { Button, Card } from "antd";
import type { RepairOrder } from "@/api/types";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import type { OrderFlow } from "./useOrderFlow";

export function OrderHandover({
  order,
  flow,
  navigate,
}: {
  order: RepairOrder;
  flow: OrderFlow;
  navigate: (tab: string) => void;
}) {
  const debt = isPositiveMoney(order.debt);
  const closed = order.status === "issued";
  return (
    <Card size="small" title={closed ? "Итог выдачи" : "Перед выдачей"}>
      <dl className="handover-list">
        <div>
          <dt>Серийный номер</dt>
          <dd>{order.device_serial_number || "Не указан"}</dd>
        </div>
        {!closed && order.device_location_code && (
          <div>
            <dt>Место хранения</dt>
            <dd>{order.device_location_code}</dd>
          </div>
        )}
        <div>
          <dt>Комплектность</dt>
          <dd>{order.completeness || "Не указана"}</dd>
        </div>
        {order.diagnosis && (
          <div>
            <dt>Заключение</dt>
            <dd>{order.diagnosis}</dd>
          </div>
        )}
        <div>
          <dt>Ремонт</dt>
          <dd>
            <Button type="link" onClick={() => navigate("work")}>
              Работ · {order.works.length} / Запчастей · {order.parts.length}
            </Button>
          </dd>
        </div>
        {order.status === "ready" || order.closure_type === "repair" ? (
          <div>
            <dt>Гарантия</dt>
            <dd>{flow.info("warranty").description}</dd>
          </div>
        ) : null}
        {!!flow.pending && (
          <div>
            <dt>Подмена</dt>
            <dd>
              <Button type="link" onClick={() => navigate("loaners")}>
                На руках · {flow.pending}
              </Button>
            </dd>
          </div>
        )}
        <div>
          <dt>{debt ? "Долг" : "Расчёты"}</dt>
          <dd>
            <Button type="link" onClick={() => navigate("payment")}>
              {debt
                ? formatMoney(order.debt)
                : order.debt.startsWith("-")
                  ? "Проверить расчёты"
                  : "Нет долга"}
            </Button>
          </dd>
        </div>
      </dl>
    </Card>
  );
}
