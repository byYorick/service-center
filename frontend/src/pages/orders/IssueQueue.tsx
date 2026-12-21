import { OrderLink } from "./OrderLink";
import { Alert, Button, Card, Space, Table, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useOrders } from "@/api/hooks/useOrders";
import type { OrderListItem } from "@/api/types";
import { formatMoney, isPositiveMoney } from "@/shared/money";

import type { Key } from "react";
type QueueProps = {
  listQuery: ReturnType<typeof useOrders>;
  selectedKeys: Key[];
  setSelectedKeys: (keys: Key[]) => void;
  page: number;
  setPage: (value: number) => void;
  blocked: boolean;
  clientId: number | null;
  wide: boolean;
};
export function IssueQueue({
  listQuery,
  selectedKeys,
  setSelectedKeys,
  page,
  setPage,
  blocked,
  clientId,
  wide,
}: QueueProps) {
  const rows = listQuery.data?.results ?? [];
  return (
    <Card
      size="small"
      title={listQuery.isSuccess ? `Готовы к выдаче · ${listQuery.data.count}` : "Готовы к выдаче"}
    >
      {listQuery.isError && (
        <Alert
          type="error"
          showIcon
          message="Не удалось загрузить очередь"
          description={listQuery.data ? "Показаны старые данные. Обновите очередь." : undefined}
          action={<Button onClick={() => void listQuery.refetch()}>Повторить</Button>}
        />
      )}
      <Table<OrderListItem>
        rowKey="id"
        scroll={wide ? { x: 520 } : undefined}
        size="small"
        loading={listQuery.isLoading || listQuery.isFetching}
        dataSource={rows}
        pagination={{
          hideOnSinglePage: true,
          current: page,
          disabled: blocked,
          pageSize: 50,
          total: listQuery.data?.count ?? 0,
          showSizeChanger: false,
          onChange: (nextPage) => {
            setSelectedKeys([]);
            setPage(nextPage);
          },
        }}
        locale={{
          emptyText: !listQuery.isSuccess ? (
            <span />
          ) : clientId ? (
            "У клиента нет готовых заказов"
          ) : (
            "Нет готовых к выдаче заказов"
          ),
        }}
        rowSelection={{
          selectedRowKeys: selectedKeys,
          getCheckboxProps: (row) => ({
            disabled: blocked,
            "aria-label": "Выбрать заказ " + row.number,
          }),
          onChange: (keys) => {
            if (!blocked) setSelectedKeys(keys);
          },
        }}
        columns={
          !wide
            ? [
                {
                  title: "Заказ и долг",
                  render: (_, row) => (
                    <Space direction="vertical" size={2}>
                      <OrderLink to={`/orders/${row.id}`}>{row.number}</OrderLink>
                      <strong>{row.client_name}</strong>
                      {row.device_label}
                      {row.promised_at && (
                        <span>Срок {dayjs(row.promised_at).format("DD.MM.YYYY HH:mm")}</span>
                      )}
                      {row.urgency === "urgent" && <Tag color="magenta">Срочный</Tag>}
                      <span>Итого {formatMoney(row.total)}</span>
                      <Typography.Text
                        strong
                        type={isPositiveMoney(row.debt) ? "danger" : undefined}
                      >
                        Долг {formatMoney(row.debt)}
                      </Typography.Text>
                    </Space>
                  ),
                },
              ]
            : [
                {
                  title: "Заказ",
                  render: (_, row) => (
                    <Space direction="vertical" size={1}>
                      <OrderLink to={`/orders/${row.id}`}>{row.number}</OrderLink>
                      {row.promised_at && (
                        <Typography.Text type={row.is_overdue ? "danger" : "secondary"}>
                          {dayjs(row.promised_at).format("DD.MM.YYYY HH:mm")}
                        </Typography.Text>
                      )}
                      {row.urgency === "urgent" && <Tag color="magenta">Срочный</Tag>}
                    </Space>
                  ),
                },
                {
                  title: "Клиент и оборудование",
                  render: (_, row) => (
                    <>
                      <strong>{row.client_name}</strong>
                      <span className="repair-empty">{row.device_label}</span>
                    </>
                  ),
                },
                {
                  title: "Сумма",
                  dataIndex: "total",
                  align: "right",
                  render: (total: string) => formatMoney(total),
                },
                {
                  title: "К оплате",
                  dataIndex: "debt",
                  align: "right",
                  render: (debt: string) => (
                    <Typography.Text type={isPositiveMoney(debt) ? "danger" : undefined}>
                      {formatMoney(debt)}
                    </Typography.Text>
                  ),
                },
              ]
        }
      />
    </Card>
  );
}
