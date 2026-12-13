import type { ReportName } from "@/api/types";
import { PERM_VIEW_COST } from "@/shared/permissions";

export type ReportGroup = "operational" | "financial" | "warehouse" | "client";

export type ReportMeta = {
  name: ReportName;
  title: string;
  description: string;
  group: ReportGroup;
  /** BR-39: скрыть пункт без warehouse.view_cost. */
  requiresViewCost: boolean;
  requiresClient: boolean;
  supportsPeriod: boolean;
  supportsDays: boolean;
  supportsOverdue: boolean;
  supportsWarehouse: boolean;
  /** Специализированная страница вместо универсального просмотрщика. */
  dedicatedPath?: string;
};

export const REPORT_METAS: ReportMeta[] = [
  {
    name: "orders-by-status",
    title: "Заказы по статусам",
    description: "Количество и суммы работ/запчастей по статусам",
    group: "operational",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "overdue-orders",
    title: "Просроченные заказы",
    description: "Обещанный срок раньше сегодня, заказ не закрыт",
    group: "operational",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "avg-repair-time",
    title: "Средний срок ремонта",
    description: "Среднее число дней по типу оборудования",
    group: "operational",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "technician-output",
    title: "Выработка мастеров",
    description: "Заказы, сумма работ и доля в выручке",
    group: "operational",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "loaners-on-hand",
    title: "Подмены на руках",
    description: "Единицы у клиентов, сроки и залоги",
    group: "operational",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: true,
    supportsWarehouse: false,
    dedicatedPath: "/reports/loaners-on-hand",
  },
  {
    name: "revenue",
    title: "Выручка",
    description: "Работы, запчасти, обмен, продажи; касса без залогов (BR-29)",
    group: "financial",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "gross-margin",
    title: "Валовая прибыль",
    description: "Маржа по направлениям: работы, новые/Б/У, обмен, продажи",
    group: "financial",
    requiresViewCost: true,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "cash",
    title: "Касса за период",
    description: "Выручка, залоги отдельно, расходы и баланс",
    group: "financial",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "purchase-expenses",
    title: "Расходы на закупки",
    description: "Суммы проведённых закупок по поставщикам",
    group: "financial",
    requiresViewCost: true,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "stock-balances",
    title: "Остатки и стоимость запаса",
    description: "По складам; давальческие отдельно, не в стоимости сервиса",
    group: "warehouse",
    requiresViewCost: true,
    requiresClient: false,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: true,
  },
  {
    name: "below-min-stock",
    title: "Ниже минимума",
    description: "Позиции со свободным собственным остатком ниже минимума",
    group: "warehouse",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "stale-lots",
    title: "Залежавшиеся партии",
    description: "Партии без движения дольше порога дней",
    group: "warehouse",
    requiresViewCost: true,
    requiresClient: false,
    supportsPeriod: false,
    supportsDays: true,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "parts-consumption",
    title: "Расход запчастей",
    description: "Ремонт vs продажа за период",
    group: "warehouse",
    requiresViewCost: false,
    requiresClient: false,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "client-stock",
    title: "Склады клиента",
    description: "Остатки давальческих партий клиента",
    group: "client",
    requiresViewCost: false,
    requiresClient: true,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: true,
  },
  {
    name: "client-repair-history",
    title: "История ремонтов клиента",
    description: "Заказы по оборудованию и объектам",
    group: "client",
    requiresViewCost: false,
    requiresClient: true,
    supportsPeriod: false,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: false,
  },
  {
    name: "client-consignment",
    title: "Ведомость давальческих",
    description: "Остатки и движение давальческих за период",
    group: "client",
    requiresViewCost: false,
    requiresClient: true,
    supportsPeriod: true,
    supportsDays: false,
    supportsOverdue: false,
    supportsWarehouse: true,
  },
];

export const REPORT_GROUP_LABELS: Record<ReportGroup, string> = {
  operational: "Операционные",
  financial: "Финансовые",
  warehouse: "Складские",
  client: "Клиентские",
};

export const MARGIN_DIRECTION_LABELS: Record<string, string> = {
  works: "Работы",
  parts_new: "Новые запчасти",
  parts_used: "Б/У запчасти",
  exchange: "Обмен",
  sales: "Продажи",
  order_discounts: "Скидки по заказам",
};

export const VIEW_COST_PERM = PERM_VIEW_COST;

export function getReportMeta(name: string): ReportMeta | undefined {
  return REPORT_METAS.find((item) => item.name === name);
}

export function reportPath(name: ReportName): string {
  const meta = getReportMeta(name);
  return meta?.dedicatedPath ?? `/reports/${name}`;
}
