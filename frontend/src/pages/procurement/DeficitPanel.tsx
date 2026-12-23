import { Alert, Button, Flex, Input, Space, Table, Tag, Typography } from "antd";
import { useState } from "react";
import Decimal from "decimal.js";
import { getApiErrorDetail } from "@/api/errors";
import { type Deficit, useProcurementList, useProcurementNeeds } from "@/api/hooks/useProcurement";
import { formatQuantity as qty } from "@/shared/quantity";
import { Link } from "react-router-dom";
import type { RequestSeed } from "./supply";
import { BasketComparison } from "./BasketComparison";

function seed(row: Deficit, requirement?: number, quantity = row.suggested): RequestSeed {
  return {
    parts: [{ value: row.part, label: row.article + " · " + row.name }],
    items: [{ part: row.part, quantity, requirement }],
  };
}
function Needs({ row, order }: { row: Deficit; order: (s: RequestSeed) => void }) {
  const needs = useProcurementNeeds(row.part);
  return (
    <Flex vertical gap="small">
      {needs.error && <Alert type="error" message={getApiErrorDetail(needs.error)} />}
      {needs.data?.length === 0 && "Нет открытых потребностей без покрытия"}
      {needs.data?.map((need) => (
        <Space wrap key={need.id}>
          <Link to={"/orders/" + need.order_id}>Заказ {need.order_number}</Link>
          <span>
            К обеспечению {qty(need.remaining)} {row.unit}
          </span>
          <Button
            size="small"
            onClick={() =>
              order(seed(row, need.id, Decimal.min(need.remaining, row.suggested).toFixed()))
            }
          >
            Заявка под заказ
          </Button>
        </Space>
      ))}
    </Flex>
  );
}
export function DeficitPanel({ onOrder }: { onOrder?: (seed: RequestSeed) => void }) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<Deficit[]>([]);
  const [basket, setBasket] = useState(false);
  const list = useProcurementList("/procurement/deficit/", { page, search });
  return (
    <Flex vertical gap="middle">
      <Flex wrap gap="small" justify="space-between">
        <Input.Search
          allowClear
          placeholder="Артикул, маркировка или название"
          onSearch={(value) => {
            setSearch(value);
            setPage(1);
          }}
        />
        <Space wrap>
          <Button type="primary" disabled={!chosen.length} onClick={() => setBasket(true)}>
            Сравнить корзину ({chosen.length})
          </Button>
          {onOrder && (
            <Button
              disabled={!chosen.length}
              onClick={() =>
                onOrder({
                  items: chosen.flatMap((r) => seed(r).items),
                  parts: chosen.flatMap((r) => seed(r).parts),
                })
              }
            >
              Заявка по выбранным
            </Button>
          )}
          {chosen.length > 0 && <Button onClick={() => setChosen([])}>Снять выбор</Button>}
        </Space>
      </Flex>
      <Typography.Text type="secondary">
        К закупке учитываются целевой запас, потребности ремонта, свободный остаток и ожидаемые
        поставки. Раскройте строку для привязки к заказу.
      </Typography.Text>
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<Deficit>
        rowKey="part"
        size="small"
        dataSource={list.data?.results}
        loading={list.isFetching}
        scroll={{ x: 865 }}
        locale={{ emptyText: "Дефицита нет" }}
        rowSelection={{
          preserveSelectedRowKeys: true,
          selectedRowKeys: chosen.map((r) => r.part),
          onChange: (_, rows) => setChosen(rows.slice(0, 50)),
          getCheckboxProps: (r) => ({
            disabled: chosen.length >= 50 && !chosen.some((item) => item.part === r.part),
          }),
        }}
        pagination={{
          current: page,
          pageSize: 25,
          total: list.data?.count,
          showSizeChanger: false,
          onChange: setPage,
        }}
        expandable={{
          expandedRowRender: (r) => (
            <Flex vertical gap="small">
              <Space wrap>
                <span>Цель {qty(r.target)}</span>
                <span>На складе {qty(r.physical)}</span>
                <span>В резерве {qty(r.reserved)}</span>
                <span>Выдано {qty(r.issued)}</span>
                <span>Карантин {qty(r.quarantine)}</span>
                <span>До минимума {qty(r.minimum_shortage)}</span>
                <span>Для ремонта не хватает {qty(r.repair_shortage)}</span>
              </Space>
              {onOrder && <Needs row={r} order={onOrder} />}
            </Flex>
          ),
        }}
        columns={[
          {
            title: "Номенклатура",
            render: (_, r) => (
              <Flex vertical>
                <Typography.Text strong>{r.name}</Typography.Text>
                <Typography.Text type="secondary">{r.article}</Typography.Text>
              </Flex>
            ),
          },
          { title: "Свободно", dataIndex: "available", render: qty },
          { title: "Потребность", dataIndex: "demand", render: qty },
          { title: "Ожидается", dataIndex: "expected", render: qty },
          {
            title: "К закупке",
            render: (_, r) => (
              <Space wrap>
                <strong>
                  {qty(r.suggested)} {r.unit}
                </strong>
                {new Decimal(r.urgent_shortage).gt(0) && (
                  <Tag color="red">Срочно {qty(r.urgent_shortage)}</Tag>
                )}
              </Space>
            ),
          },
          {
            title: "",
            render: (_, r) =>
              onOrder && <Button onClick={() => onOrder(seed(r))}>Создать заявку</Button>,
          },
        ]}
      />
      {basket && (
        <BasketComparison initial={chosen} close={() => setBasket(false)} order={onOrder} />
      )}
    </Flex>
  );
}
