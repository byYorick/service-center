import { ContinueRepair } from "./orders/ContinueRepair";
import { Alert, Button, Empty, Spin, Tag } from "antd";
import {
  ArrowRightOutlined,
  CheckCircleOutlined,
  InboxOutlined,
  ToolOutlined,
  DatabaseOutlined,
  ShoppingCartOutlined,
  AppstoreOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import { Link, useSearchParams } from "react-router-dom";
import { useOrders } from "@/api/hooks/useOrders";
import { useDashboard } from "@/api/hooks/useReports";
import { useHealth } from "@/api/hooks/useHealth";
import { useAuth } from "@/auth/useAuth";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import {
  PERM_VIEW_PURCHASE,
  canCreateOrder,
  canIssueOrders,
  canWorkOrders,
} from "@/shared/permissions";
import { formatMoney } from "@/shared/money";
import { useRestoreOrders } from "./orders/useRestoreOrders";
import { OrderLink } from "./orders/OrderLink";

const queues = [
  { title: "В работе", key: "open", query: "status_group=open" },
  { title: "Сегодня", key: "today", query: "focus=today" },
  { title: "Перезвонить", key: "call", query: "focus=call" },
  { title: "Просрочено", key: "late", query: "overdue=true" },
  { title: "Ждём детали", key: "parts", query: "status=awaiting_parts" },
  { title: "Испытания", key: "quality", query: "status=quality_check" },
];

function Queue() {
  const { role, me } = useAuth();
  const [params, setParams] = useSearchParams();
  const filter = queues.find((item) => item.key === params.get("queue")) ?? queues[0];
  const mine = role === "admin" && params.get("mine") === "1";
  function selectQueue(queue: typeof filter, onlyMine: boolean) {
    const next = new URLSearchParams(params);
    if (queue === queues[0]) next.delete("queue");
    else next.set("queue", queue.key);
    if (onlyMine) next.set("mine", "1");
    else next.delete("mine");
    setParams(next, { replace: true });
  }
  const query = filter.query + (mine ? "&technician=" + me?.id : "");
  const orders = useOrders({ ...Object.fromEntries(new URLSearchParams(query)), page_size: 8 });
  useRestoreOrders(orders.isSuccess);
  return (
    <section className="work-queue">
      <div className="queue-heading">
        <h2>{role === "technician" ? "Мои заказы" : "Очередь ремонта"}</h2>
        <Link to={"/orders?" + query}>
          Все заказы {orders.data && "· " + orders.data.count} <ArrowRightOutlined />
        </Link>
      </div>
      {me && <ContinueRepair user={me.id} key={me.id} />}
      <div className="queue-filters">
        {queues.map((item) => (
          <button
            type="button"
            key={item.query}
            aria-pressed={item === filter}
            onClick={() => selectQueue(item, mine)}
          >
            {item.title}
          </button>
        ))}
        {role === "admin" && (
          <button
            className="only-mine"
            type="button"
            aria-pressed={mine}
            onClick={() => selectQueue(filter, !mine)}
          >
            Только мои
          </button>
        )}
      </div>
      {orders.isError ? (
        <Alert
          type="error"
          message="Не удалось загрузить заказы"
          action={<Button onClick={() => void orders.refetch()}>Повторить</Button>}
        />
      ) : orders.isLoading ? (
        <Spin />
      ) : !orders.data?.results.length ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="В этой очереди нет заказов" />
      ) : (
        orders.data.results.map((row) => (
          <OrderLink key={row.id} className="queue-row" to={"/orders/" + row.id}>
            <strong>{row.number}</strong>
            <div className="queue-device">
              <b>{row.device_label}</b>
              <span>{row.client_name}</span>
            </div>
            <div>
              <Tag
                color={
                  row.status === "ready"
                    ? "green"
                    : row.status === "awaiting_parts"
                      ? "gold"
                      : "processing"
                }
              >
                {ORDER_STATUS_LABELS[row.status]}
              </Tag>
              {row.urgency === "urgent" && <Tag color="red">Срочный</Tag>}
            </div>
            <span className={row.is_overdue ? "late" : ""}>
              {row.is_overdue && "Просрочен · "}
              {row.timing?.callback_due && "Перезвонить · "}
              {row.promised_at ? dayjs(row.promised_at).format("DD.MM · HH:mm") : "Без срока"}
            </span>
          </OrderLink>
        ))
      )}
    </section>
  );
}

export function HomePage() {
  const { role, permissions, hasPermission, me } = useAuth();
  const health = useHealth();
  const dashboard = useDashboard();
  const master = role === "technician";
  const stock = role === "storekeeper";
  const personal = useOrders(
    { technician: me?.id, status_group: "open", page_size: 1 },
    { enabled: master && !!me },
  );
  const tiles = dashboard.data?.tiles ?? [];
  const count = (key: string) => tiles.find((tile) => tile.key === key)?.value;
  const repair = canWorkOrders(role, permissions) && !stock;
  const actions = stock
    ? [
        { href: "/parts", icon: <AppstoreOutlined />, title: "Номенклатура" },
        { href: "/stock", icon: <DatabaseOutlined />, title: "Остатки" },
        ...(hasPermission(PERM_VIEW_PURCHASE)
          ? [{ href: "/purchases", icon: <ShoppingCartOutlined />, title: "Закупки" }]
          : []),
      ]
    : [
        ...(canCreateOrder(role, permissions)
          ? [{ href: "/orders/intake", icon: <InboxOutlined />, title: "Приёмка" }]
          : []),
        ...(repair
          ? [
              {
                href: "/orders?status_group=open",
                icon: <ToolOutlined />,
                title: "Ремонт",
                value: master ? personal.data?.count : count("orders_in_progress"),
              },
            ]
          : []),
        ...(canIssueOrders(role, permissions)
          ? [
              {
                href: "/orders/issue",
                icon: <CheckCircleOutlined />,
                title: "Выдача",
                value: count("orders_ready"),
              },
            ]
          : []),
      ];
  return (
    <div className="work-home">
      <div className="queue-heading">
        <h1>{stock ? "Склад" : "Мастерская"}</h1>
        <span>
          {new Intl.DateTimeFormat("ru-RU", {
            day: "numeric",
            month: "long",
            weekday: "long",
          }).format(new Date())}
        </span>
      </div>
      <nav className="work-actions" aria-label="Быстрые действия">
        {actions.map((action) => (
          <Link key={action.href} to={action.href}>
            <span className="action-symbol">{action.icon}</span>
            {action.title}
            {"value" in action && action.value != null && (
              <span className="action-count">{action.value}</span>
            )}
            <ArrowRightOutlined />
          </Link>
        ))}
      </nav>
      {repair && <Queue />}
      <div className="work-shortcuts">
        {!stock && (
          <>
            <Link to="/parts">Номенклатура</Link>
            <Link to="/stock">Остатки</Link>
          </>
        )}
        <Link to="/stock?only_below_available_min=true">Дефицит</Link>
        {role === "receptionist" && <Link to="/clients">Клиенты</Link>}
        {role === "admin" && <Link to="/orders?issued_with_debt=true">Выданы с долгом</Link>}
        {master && <Link to="/orders?urgency=urgent&status_group=open">Срочные</Link>}
      </div>
      {dashboard.isError && (
        <Alert
          type="warning"
          message="Сводка недоступна"
          action={
            <Button icon={<ReloadOutlined />} onClick={() => void dashboard.refetch()}>
              Обновить
            </Button>
          }
        />
      )}
      <div className="work-stats">
        {tiles
          .filter(
            (t) =>
              !(master && t.key.startsWith("orders_")) &&
              (!repair || !["orders_in_progress", "orders_ready"].includes(t.key)),
          )
          .map((t) => (
            <Link key={t.key} to={t.href}>
              {t.title}
              <b>{t.key === "revenue_today" ? formatMoney(t.value) : t.value}</b>
            </Link>
          ))}
      </div>
      {(health.isError || (health.data && !health.data.database)) && (
        <Alert type="error" message="Проверьте соединение с сервером и базой данных" />
      )}
    </div>
  );
}
