import { Button } from "antd";
import { notification } from "@/shared/feedback";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import type { OrderListItem } from "@/api/types";

export async function copyMessage(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    notification.success({ message: "Текст скопирован" });
  } catch {
    notification.warning({ message: "Выделите текст и скопируйте вручную" });
  }
}

export function ReadyMessages({
  orders,
  checked,
  disabled,
}: {
  orders: OrderListItem[];
  checked: (action: () => Promise<void>) => Promise<void>;
  disabled: boolean;
}) {
  const groups = new Map<number, OrderListItem[]>();
  for (const row of orders) {
    if (row.status !== "ready") continue;
    const lines = groups.get(row.client) ?? [];
    lines.push(row);
    groups.set(row.client, lines);
  }
  return (
    <>
      {Array.from(groups, ([id, rows]) => {
        const text = [
          "Здравствуйте! К выдаче готовы следующие аппараты.",
          ...rows.map(
            (row) =>
              "№" +
              row.number +
              " · " +
              row.device_label +
              (isPositiveMoney(row.debt) ? " · к доплате " + formatMoney(row.debt) : ""),
          ),
        ].join("\n");
        return (
          <details key={id}>
            <summary>
              Сообщение · {rows[0].client_name} · №{id}
            </summary>
            <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", userSelect: "text" }}>
              {text}
            </p>
            <Button disabled={disabled} onClick={() => void checked(() => copyMessage(text))}>
              Скопировать
            </Button>
          </details>
        );
      })}
    </>
  );
}
