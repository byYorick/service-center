import { useState } from "react";
import { Alert, Button, Card, Empty, Spin } from "antd";
import dayjs from "dayjs";
import { useTimelineRows } from "@/api/hooks/useTimelineRows";
import { useOrderPayments } from "@/api/hooks/usePayments";
import { useOrderHistory } from "@/api/hooks/useOrders";
import type { RepairOrder } from "@/api/types";
import { ORDER_STATUS_LABELS, PAYMENT_KIND_LABELS, PAYMENT_METHOD_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { ATTACHMENT_KINDS, DECISIONS, ENTRY_KINDS } from "./diagnostics/labels";
import { isStatus, stages } from "./useOrderFlow";

const groups = ["Все", "Статусы", "Диагностика", "Ремонт", "Расчёты", "Документы"] as const;
type Group = (typeof groups)[number];
type Event = {
  key: string;
  time: string;
  group: Exclude<Group, "Все">;
  section: string;
  title: string;
  text?: string;
  author?: string;
};

function estimate(amount: string | null) {
  return amount == null ? "Без оценки" : formatMoney(amount);
}

export function OrderTimeline({
  order,
  navigate,
}: {
  order: RepairOrder;
  navigate: (tab: string) => void;
}) {
  const [filter, setFilter] = useState<Group>("Все");
  const [limit, setLimit] = useState(20);
  const statuses = useOrderHistory(order.id);
  const payments = useOrderPayments(order.id);
  const diagnostics = useTimelineRows(order.id, "diagnostics");
  const approvals = useTimelineRows(order.id, "approvals");
  const estimates = useTimelineRows(order.id, "estimate-changes");
  const attachments = useTimelineRows(order.id, "attachments");
  const protocols = useTimelineRows(order.id, "quality");
  const sources = [statuses, payments, diagnostics, approvals, estimates, attachments, protocols];
  const failed = sources.filter((q) => q.isError);
  const loading = sources.some((q) => q.isFetching);
  const events: Event[] = [];
  for (const row of statuses.data ?? []) {
    const from = isStatus(row.from_status) ? ORDER_STATUS_LABELS[row.from_status] + " → " : "";
    events.push({
      key: "status-" + row.id,
      time: row.created_at,
      group: "Статусы",
      section: stages[row.to_status][1],
      title: from + ORDER_STATUS_LABELS[row.to_status],
      text: row.comment,
      author: row.user_name || "#" + row.user,
    });
  }
  if (statuses.data && !statuses.data.some((row) => row.to_status === "accepted")) {
    events.push({
      key: "accepted",
      time: order.accepted_at,
      group: "Статусы",
      section: "overview",
      title: "Приём оборудования",
      author: order.receptionist_name,
    });
  }
  for (const row of diagnostics.data ?? []) {
    events.push({
      key: "entry-" + row.id,
      time: row.created_at,
      group: "Диагностика",
      section: "diagnostics",
      title: ENTRY_KINDS[row.kind],
      text: row.text,
      author: row.author_name,
    });
  }
  for (const row of estimates.data ?? []) {
    events.push({
      key: "estimate-" + row.id,
      time: row.created_at,
      group: "Расчёты",
      section: "estimate",
      title: "Смета · " + estimate(row.previous) + " → " + estimate(row.amount),
      author: row.author_name,
    });
  }
  for (const row of approvals.data ?? []) {
    events.push({
      key: "approval-" + row.id,
      time: row.created_at,
      group: "Расчёты",
      section: "approvals",
      title: DECISIONS[row.decision] + " · " + estimate(row.amount),
      author: row.author_name,
      text: [row.channel, row.comment].filter(Boolean).join(" · "),
    });
  }
  for (const row of order.works) {
    events.push({
      key: "work-" + row.id,
      time: row.created_at,
      group: "Ремонт",
      section: "work",
      title: "Работа · " + row.work_type_name,
      text: formatMoney(row.line_total),
    });
  }
  for (const row of order.parts) {
    events.push({
      key: "part-" + row.id,
      time: row.created_at,
      group: "Ремонт",
      section: "work",
      title: "Запчасть · " + row.part_name,
      text: row.part_article + " · " + formatMoney(row.line_total),
    });
  }
  for (const row of protocols.data ?? []) {
    events.push({
      key: "test-" + row.id,
      time: row.created_at,
      group: "Ремонт",
      section: "quality",
      title:
        "Протокол №" +
        row.id +
        (row.outcome === "pass" ? " · Испытания пройдены" : " · Испытания не пройдены"),
      author: row.author_name,
    });
  }
  for (const row of attachments.data ?? []) {
    events.push({
      key: "file-" + row.id,
      time: row.created_at,
      group: "Документы",
      section: "attachments",
      title: ATTACHMENT_KINDS[row.kind],
      text: row.filename,
      author: row.uploaded_by_name,
    });
  }
  for (const row of payments.data ?? []) {
    events.push({
      key: "payment-" + row.id,
      time: row.created_at,
      group: "Расчёты",
      section: "payment",
      title: PAYMENT_KIND_LABELS[row.kind] + " · " + formatMoney(row.amount),
      text: [PAYMENT_METHOD_LABELS[row.method], row.comment].filter(Boolean).join(" · "),
      author: row.user_name,
    });
  }
  const visible = events
    .filter((e) => filter === "Все" || e.group === filter)
    .sort((a, b) => Date.parse(b.time) - Date.parse(a.time));
  return (
    <Card size="small" title="Хронология заказа" extra={loading && <Spin size="small" />}>
      <div className="queue-filters" role="group" aria-label="События заказа">
        {groups.map((key) => (
          <button
            type="button"
            key={key}
            aria-pressed={key === filter}
            onClick={() => {
              setFilter(key);
              setLimit(20);
            }}
          >
            {key}
          </button>
        ))}
      </div>
      {!!failed.length && (
        <Alert
          type="warning"
          message="Часть событий не загружена"
          action={
            <Button onClick={() => failed.forEach((q) => void q.refetch())}>Повторить</Button>
          }
        />
      )}
      <ol className="order-timeline" aria-label="Хронология заказа">
        {visible.slice(0, limit).map((event) => (
          <li key={event.key}>
            <time dateTime={event.time}>{dayjs(event.time).format("DD.MM.YYYY · HH:mm")}</time>
            <div>
              <button type="button" onClick={() => navigate(event.section)}>
                {event.title}
              </button>
              {event.text && <p>{event.text}</p>}
              {event.author && <small>{event.author}</small>}
            </div>
          </li>
        ))}
      </ol>
      {!visible.length && !loading && !failed.length && (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Нет событий" />
      )}
      {visible.length > limit && <Button onClick={() => setLimit(limit + 20)}>Показать ещё</Button>}
    </Card>
  );
}
