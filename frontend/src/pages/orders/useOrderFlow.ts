import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useEffect, useState } from "react";
import type { OrderStatus, OrderStatusChange, RepairOrder } from "@/api/types";
import { useTechnicalList } from "@/api/hooks/useDiagnostics";
import { useOrderRequirements } from "@/api/hooks/useOrderRequirements";
import { useOrderLoaners } from "@/api/hooks/useLoaners";
import { useOrderPayments } from "@/api/hooks/usePayments";
import { useProcurementList } from "@/api/hooks/useProcurement";
import { useAuth } from "@/auth/useAuth";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PERM_VIEW_PURCHASE, PERM_VIEW_COST } from "@/shared/permissions";
import { DECISIONS } from "./diagnostics/labels";

export const stages = {
  accepted: ["Приёмка", "overview", "Проверьте комплектацию, неисправность и назначьте мастера."],
  diagnostics: [
    "Диагностика",
    "diagnostics",
    "Зафиксируйте результаты в журнале. Перейдите к смете или сразу к ремонту.",
  ],
  estimate: [
    "Составление сметы",
    "estimate",
    "Укажите предварительную стоимость и передайте её на согласование.",
  ],
  approval: ["Согласование", "approvals", "Запишите решение клиента по актуальной смете."],
  stock: [
    "Проверка запчастей",
    "stock",
    "Проверьте наличие. Зарезервируйте детали или оформите закупку.",
  ],
  awaiting_parts: [
    "Ожидание запчастей",
    "stock",
    "Проверьте поставки и резерв. После получения деталей начните ремонт.",
  ],
  in_repair: [
    "Ремонт",
    "work",
    "Внесите работы и использованные детали. Передайте заказ на испытания.",
  ],
  quality_check: [
    "Испытания",
    "quality",
    "Заполните протокол. Если проверка не пройдена, укажите причину возврата в ремонт.",
  ],
  ready: ["Готов к выдаче", "handover", "Проверьте расчёты и возврат подмены перед выдачей."],
  payment: ["Оплата", "payment", "Проверьте долг и внесите оплату при необходимости."],
  issued: ["Выдача", "handover", "Проверьте итоговые суммы и подтвердите выдачу."],
  warranty: ["Гарантия", "handover", "Гарантийный возврат создаёт отдельный заказ после выдачи."],
  declined: [
    "Отказ клиента",
    "approvals",
    "Зафиксируйте отказ клиента и подготовьте оборудование к выдаче.",
  ],
  irreparable: [
    "Неремонтопригоден",
    "diagnostics",
    "Зафиксируйте техническое заключение и подготовьте оборудование к выдаче.",
  ],
} as const satisfies Record<
  OrderStatus | "estimate" | "stock" | "payment" | "warranty",
  readonly [string, string, string]
>;
export type Stage = keyof typeof stages;
export function isStage(key: string | null): key is Stage {
  return !!key && Object.hasOwn(stages, key);
}
export function isStatus(key: string): key is OrderStatus {
  return Object.hasOwn(ORDER_STATUS_LABELS, key);
}
export const stageKeys = Object.keys(stages).filter(isStage);

function elapsed(start: string, end: string | undefined, now: number) {
  const minutes = Math.max(0, dayjs(end ?? now).diff(start, "minute"));
  if (minutes < 1) return "менее минуты";
  if (minutes < 60) return minutes + " мин";
  if (minutes < 1440) return Math.floor(minutes / 60) + " ч " + (minutes % 60) + " мин";
  return Math.floor(minutes / 1440) + " дн " + Math.floor((minutes % 1440) / 60) + " ч";
}
export const stamp = (date: string) => dayjs(date).format("DD.MM.YYYY HH:mm");

export function useOrderFlow(order: RepairOrder, history: OrderStatusChange[]) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60000);
    return () => clearInterval(timer);
  }, []);
  const { hasPermission, role } = useAuth();
  const supply = hasPermission(PERM_VIEW_COST) && hasPermission(PERM_VIEW_PURCHASE);
  const requests = useProcurementList("/purchase-requests/", { order: order.id, page: 1 }, supply);
  const parts = useOrderRequirements(order.id);
  const approvals = useTechnicalList(order.id, "approvals", 1);
  const loans = useOrderLoaners(order.id);
  const payments = useOrderPayments(order.id);
  const needs = parts.data?.filter((p) => !p.cancelled_at);
  const outstanding = needs?.filter((p) => isPositiveMoney(p.outstanding)).length;
  const reserved = new Set(
    needs
      ?.flatMap((p) => p.reservations)
      .filter((r) => isPositiveMoney(r.reserved))
      .map((r) => r.lot),
  ).size;
  const latest = approvals.data?.results[0];
  const pending = loans.data?.filter((row) => row.resolution === "pending").length;
  const advances = payments.data?.filter((row) => row.kind === "advance");
  const until = order.closed_at ? dayjs(order.closed_at).add(order.warranty_days, "day") : null;
  const expired = until && until.valueOf() < now;
  const canWarranty = !!until && !expired && (role === "admin" || role === "receptionist");
  const { navigation } = order;
  const allowed = order.available_transitions.filter(isStatus);
  if (navigation.can_issue_with_debt) allowed.push("issued");
  const entries = history.map((event, i) => {
    const next = history[i + 1];
    const end = event.to_status === "issued" ? event.created_at : next?.created_at;
    return { event, next, end, duration: elapsed(event.created_at, end, now) };
  });
  const extra: Partial<Record<Stage, string>> = {
    estimate: order.estimate != null ? formatMoney(order.estimate) : "Сумма не указана",
    stock: needs
      ? needs.length
        ? `Без обеспечения · ${outstanding} из ${needs.length}`
        : "Нет потребностей"
      : parts.isError
        ? "Ошибка загрузки"
        : "Загрузка…",
    payment: new Decimal(order.debt).lt(0)
      ? "Проверьте расчёты · " + formatMoney(order.debt)
      : isPositiveMoney(order.debt)
        ? "Долг " + formatMoney(order.debt)
        : isPositiveMoney(order.paid)
          ? "Оплачено " + formatMoney(order.paid)
          : "Нет долга",
    warranty: until
      ? (expired ? "Истекла " : "До ") + until.format("DD.MM.YYYY")
      : `${order.warranty_days} дн. с выдачи`,
  };
  const processes = [
    { label: "Склад", value: extra.stock, stage: "stock" },
    {
      label: "Резервы",
      value: needs ? `Партий в резерве · ${reserved}` : extra.stock,
      stage: "stock",
    },
    ...(supply
      ? [
          {
            label: "Закупки",
            value: requests.data
              ? "Заявок · " + requests.data.count
              : requests.isError
                ? "Ошибка загрузки"
                : "Загрузка…",
            stage: "awaiting_parts" as const,
          },
        ]
      : []),
    {
      label: "Доп. согласования",
      value: latest
        ? latest.outdated || latest.amount !== order.estimate
          ? "Смета изменилась"
          : DECISIONS[latest.decision]
        : approvals.data
          ? "Нет решений"
          : approvals.isError
            ? "Ошибка загрузки"
            : "Загрузка…",
      stage: "approval",
    },
    {
      label: "Предоплата",
      value: advances
        ? "Авансов · " + advances.length
        : payments.isError
          ? "Ошибка загрузки"
          : "Загрузка…",
      stage: "payment",
    },
    {
      label: "Подмена",
      value: loans.data
        ? pending
          ? "На руках · " + pending
          : loans.data.length
            ? "Закрыта"
            : "Не выдавалась"
        : loans.isError
          ? "Ошибка загрузки"
          : "Загрузка…",
      stage: "loaners",
    },
  ] as const;
  function upcoming(key: Stage) {
    if (key === "declined" || key === "irreparable") return "Ветка без ремонта";
    if (key === "awaiting_parts" && order.status === "approval") return "При нехватке деталей";
    if (
      history.some(
        (event) =>
          event.to_status === "in_repair" &&
          ["accepted", "diagnostics", "approval"].includes(event.from_status),
      ) &&
      ["diagnostics", "approval", "awaiting_parts"].includes(key)
    )
      return "Пропущено";
    if (["declined", "irreparable", "issued"].includes(order.status)) return "Не использовано";
    return "Впереди";
  }
  function info(key: Stage) {
    const visits = entries.filter((row) => row.event.to_status === key);
    const visit = visits.at(-1);
    const current = key === order.status;
    const available = isStatus(key) && allowed.includes(key);
    const blocked = navigation.blocked[key];
    const technician = [
      "diagnostics",
      "in_repair",
      "quality_check",
      "irreparable",
      "estimate",
    ].includes(key);
    const responsible = technician
      ? order.technician_name || "Мастер не назначен"
      : key === "stock" || key === "awaiting_parts"
        ? "Склад"
        : order.receptionist_name || "Приёмщик";
    const start = visit?.event.created_at ?? (key === "accepted" ? order.accepted_at : undefined);
    const end =
      visit?.end ??
      (key === "accepted" && !visit
        ? history.find((row) => row.from_status === "accepted")?.created_at
        : undefined);
    const result = visit?.next
      ? "→ " + stages[visit.next.to_status][0]
      : key === "issued" && current
        ? "Заказ закрыт"
        : undefined;
    const state = current
      ? "current"
      : available
        ? "available"
        : blocked
          ? "blocked"
          : visit || key === "accepted"
            ? "past"
            : isStatus(key)
              ? "future"
              : "task";
    const description =
      extra[key] ??
      (current
        ? key === "issued"
          ? "Выдано"
          : order.is_overdue
            ? "Срок заказа истёк"
            : "Сейчас"
        : available
          ? "Можно перейти"
          : blocked
            ? "Заблокировано"
            : (result ?? (key === "accepted" ? "Пройдено" : upcoming(key))));
    return {
      visits,
      visit,
      current,
      available,
      blocked,
      responsible,
      start,
      end,
      result,
      state,
      description,
    };
  }
  return { info, processes, supply, canWarranty, expired, allowed, pending, outstanding };
}
export type OrderFlow = ReturnType<typeof useOrderFlow>;
