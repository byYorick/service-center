import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Select, Flex, Input, Space, Tag, Typography } from "antd";
import { useState } from "react";
import Decimal from "decimal.js";
import { getApiErrorDetail } from "@/api/errors";
import {
  useOfferComparison,
  type Deficit,
  useProcurementList,
  useProcurementNeeds,
} from "@/api/hooks/useProcurement";
import { formatQuantity as qty } from "@/shared/quantity";
import { Link } from "react-router-dom";
import type { RequestSeed } from "./supply";
import { BasketComparison } from "./BasketComparison";

const amount = (r: Deficit) => Decimal.max(r.suggested, r.deadline_shortage).toFixed();
function seed(row: Deficit, requirement?: number, quantity = amount(row)): RequestSeed {
  return {
    parts: [{ value: row.part, label: row.article + " · " + row.name }],
    items: [{ part: row.part, quantity, requirement }],
  };
}
function Needs({ row, order }: { row: Deficit; order?: (s: RequestSeed) => void }) {
  const needs = useProcurementNeeds(row.part);
  const quotes = useOfferComparison(row.part, Number(amount(row)) > 0 ? amount(row) : undefined);
  return (
    <Flex vertical gap="small">
      {row.needs.map((n, i) => (
        <div key={i}>
          <Link to={"/orders/" + n.order}>Заказ {n.number}</Link> · {n.due || "Срок не задан"} ·
          покрыто {qty(n.covered)} · осталось {qty(n.amount)}
        </div>
      ))}
      {row.arrivals.map((a, i) => (
        <div key={i}>
          <Tag color={a.late ? "red" : "blue"}>Заявка №{a.request}</Tag>
          {a.supplier} · {a.eta || "Дата неизвестна"} · {qty(a.amount)}, закреплено{" "}
          {qty(a.committed)} {a.late && " · задержка"}
        </div>
      ))}
      {Number(row.deadline_shortage) > 0 && (
        <Alert
          type="warning"
          message={
            "К сроку не хватает " +
            qty(row.deadline_shortage) +
            ". Проверьте ускорение поставки или аналог. Дополнительная закупка может создать излишек."
          }
        />
      )}
      {quotes.data
        ?.filter((x) => x.fresh)
        .map((x) => (
          <div key={x.offer.id}>
            {x.offer.supplier_name} · минимум {qty(x.offer.minimum_quantity ?? "1")}, шаг{" "}
            {qty(x.offer.order_multiple ?? "1")}, упаковка {qty(x.offer.pack_size ?? "1")} ·{" "}
            {qty(amount(row))} за {new Decimal(amount(row)).mul(x.offer.unit_price).toFixed(2)} →{" "}
            {qty(x.quantity)} за {x.goods_total} {x.offer.currency} ·{" "}
            {x.offer.lead_days == null ? "Срок неизвестен" : x.offer.lead_days + " дн."} · сверх
            общего дефицита{" "}
            {qty(Decimal.max(0, new Decimal(x.quantity).minus(row.suggested)).toFixed())}
          </div>
        ))}
      {needs.error && <Alert type="error" message={getApiErrorDetail(needs.error)} />}
      {needs.data?.length === 0 && "Нет открытых потребностей без покрытия"}
      {needs.data?.map((need) => (
        <Space wrap key={need.id}>
          <Link to={"/orders/" + need.order_id}>Заказ {need.order_number}</Link>
          <span>
            К обеспечению {qty(need.remaining)} {row.unit}
          </span>
          {order && (
            <Button
              size="small"
              disabled={!Number(amount(row))}
              onClick={() =>
                order(seed(row, need.id, Decimal.min(need.remaining, amount(row)).toFixed()))
              }
            >
              Заявка под заказ
            </Button>
          )}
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
  const [focus, setFocus] = useState("");
  const list = useProcurementList("/procurement/deficit/", { page, search, focus });
  return (
    <Flex vertical gap="middle">
      <Flex wrap gap="small" justify="space-between">
        <Select
          aria-label="Отбор дефицита"
          style={{ width: 230 }}
          value={focus}
          options={[
            "Весь дефицит",
            "Нужно сегодня",
            "Опаздывает поставщик",
            "Уже заказано",
            "Нет актуальной цены",
          ].map((label, i) => ({ label, value: ["", "today", "late", "ordered", "unpriced"][i] }))}
          onChange={(v) => {
            setFocus(v);
            setPage(1);
            setChosen([]);
          }}
        />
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
        locale={{ emptyText: "Дефицита нет" }}
        rowSelection={{
          preserveSelectedRowKeys: true,
          selectedRowKeys: chosen.map((r) => r.part),
          onChange: (_, rows) =>
            setChosen(rows.slice(0, 50).map((r) => ({ ...r, suggested: amount(r) }))),
          getCheckboxProps: (r) => ({
            disabled:
              !Number(amount(r)) ||
              (chosen.length >= 50 && !chosen.some((item) => item.part === r.part)),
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
              <Needs row={r} order={onOrder} />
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
          {
            title: "К сроку",
            render: (_, r) =>
              r.deadline ? (
                <Tag color="red">
                  С {r.deadline} · максимум −{qty(r.deadline_shortage)}
                </Tag>
              ) : (
                "—"
              ),
          },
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
              onOrder && (
                <Button disabled={!Number(amount(r))} onClick={() => onOrder(seed(r))}>
                  Создать заявку
                </Button>
              ),
          },
        ]}
      />
      {basket && (
        <BasketComparison initial={chosen} close={() => setBasket(false)} order={onOrder} />
      )}
    </Flex>
  );
}
