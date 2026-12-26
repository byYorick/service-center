import { Alert, Button, Flex, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import type { OfferFeedCandidate } from "@/api/hooks/useIntegrationPreview";
import { getApiErrorDetail } from "@/api/errors";
import {
  type SupplierOffer,
  useOfferComparison,
  useProcurementList,
} from "@/api/hooks/useProcurement";
import { EntitySelect } from "@/components/EntitySelect";
import { OfferForm } from "./OfferForm";
import { type RequestSeed, quantityRule, normalize } from "./supply";
import { formatQuantity } from "@/shared/quantity";

import { BasketComparison } from "./BasketComparison";
import { OfferFeedDialog } from "./OfferFeedDialog";

const CURRENCIES = ["RUB", "USD", "EUR", "CNY"];
const AVAILABILITY = { enough: "Достаточно", shortfall: "Не хватает", unknown: "Неизвестно" };

function Comparison({
  onClose,
  order,
}: {
  onClose: () => void;
  order?: (seed: RequestSeed) => void;
}) {
  const [query, setQuery] = useState<{ part: number; quantity: string }>();
  const quotes = useOfferComparison(query?.part, query?.quantity);
  return (
    <Modal title="Сравнить предложения" open width={1000} footer={null} onCancel={onClose}>
      <Form
        layout="inline"
        initialValues={{ quantity: "1" }}
        onValuesChange={() => setQuery(undefined)}
        onFinish={setQuery}
        style={{ marginBottom: 16 }}
      >
        <Form.Item
          name="part"
          label="Номенклатура"
          rules={[{ required: true }]}
          style={{ width: "min(360px, 100%)", marginBottom: 8 }}
        >
          <EntitySelect entity="part" />
        </Form.Item>
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={normalize}
          rules={[{ required: true }, quantityRule]}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        <Button type="primary" htmlType="submit">
          Сравнить
        </Button>
      </Form>
      {quotes.error && <Alert type="error" message={getApiErrorDetail(quotes.error)} />}
      <Table
        rowKey={(row) => row.offer.id}
        dataSource={quotes.data}
        loading={quotes.isFetching}
        pagination={false}
        scroll={{ x: 890 }}
        columns={[
          {
            title: "Поставщик",
            render: (_, row) => (
              <Flex vertical>
                {row.offer.supplier_name}
                <strong>{row.offer.vendor_sku}</strong>
              </Flex>
            ),
          },
          { title: "К заказу", dataIndex: "quantity" },
          { title: "Товар", render: (_, row) => `${row.goods_total} ${row.offer.currency}` },
          {
            title: "С доставкой",
            render: (_, row) =>
              row.total === null ? "Доставка неизвестна" : `${row.total} ${row.offer.currency}`,
          },
          {
            title: "Срок",
            render: (_, row) =>
              row.offer.lead_days == null ? "Неизвестно" : `${row.offer.lead_days} дн.`,
          },
          {
            title: "Данные",
            render: (_, row) =>
              row.fresh ? AVAILABILITY[row.availability] : <Tag color="warning">Устарели</Tag>,
          },
          {
            title: "",
            render: (_, row) =>
              order && (
                <Button
                  disabled={!row.fresh}
                  onClick={() => {
                    const o = row.offer;
                    order({
                      supplier: { value: o.supplier, label: o.supplier_name },
                      parts: [{ value: o.part, label: o.part_article + " · " + o.part_name }],
                      items: [{ part: o.part, quantity: row.quantity, offer: o.id }],
                      expected:
                        o.lead_days == null
                          ? undefined
                          : dayjs().add(o.lead_days, "day").format("YYYY-MM-DD"),
                    });
                    onClose();
                  }}
                >
                  В заявку
                </Button>
              ),
          },
        ]}
      />
    </Modal>
  );
}

export function OffersPanel({
  editable,
  order,
  importOffers,
}: {
  editable: boolean;
  order?: (s: RequestSeed) => void;
  importOffers?: () => void;
}) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [currency, setCurrency] = useState<string>();
  const list = useProcurementList("/supplier-offers/", { search, page, currency });
  const [editing, setEditing] = useState<SupplierOffer | "new">();
  const [feed, setFeed] = useState(false);
  const [draft, setDraft] = useState<OfferFeedCandidate>();
  const [basket, setBasket] = useState(false);
  const [comparing, setComparing] = useState(false);
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="Поставщик, артикул или наименование"
          onSearch={(value) => {
            setSearch(value);
            setPage(1);
          }}
        />
        <Select
          allowClear
          aria-label="Валюта предложений"
          placeholder="Все валюты"
          options={CURRENCIES.map((value) => ({ value }))}
          onChange={(v: string) => {
            setCurrency(v);
            setPage(1);
          }}
        />
        {importOffers && <Button onClick={importOffers}>Загрузить прайс XLSX / CSV</Button>}
        {editable && (
          <Button type="primary" onClick={() => setEditing("new")}>
            Добавить предложение
          </Button>
        )}
        {editable && <Button onClick={() => setFeed(true)}>Проверить выгрузку API</Button>}
        <Button onClick={() => setBasket(true)}>Сравнить корзину</Button>
        <Button onClick={() => setComparing(true)}>Сравнить предложения</Button>
      </Space>
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<SupplierOffer>
        rowKey="id"
        dataSource={list.data?.results}
        loading={list.isFetching}
        scroll={{ x: 980 }}
        expandable={{
          expandedRowRender: (r) => (
            <Space wrap>
              <span>Упаковка {formatQuantity(r.pack_size ?? "1")}</span>
              <span>Минимум {formatQuantity(r.minimum_quantity ?? "1")}</span>
              <span>Кратность {formatQuantity(r.order_multiple ?? "1")}</span>
              <span>Проверено {dayjs(r.observed_at).format("DD.MM.YYYY HH:mm")}</span>
              <span>Источник {r.source}</span>
            </Space>
          ),
        }}
        pagination={{
          current: page,
          pageSize: 25,
          total: list.data?.count,
          showSizeChanger: false,
          onChange: setPage,
        }}
        columns={[
          { title: "Поставщик", dataIndex: "supplier_name" },
          { title: "Номенклатура", render: (_, row) => `${row.part_article} · ${row.part_name}` },
          {
            title: "Артикул поставщика",
            render: (_, row) =>
              row.url ? (
                <a href={row.url} target="_blank" rel="noreferrer">
                  {row.vendor_sku}
                </a>
              ) : (
                row.vendor_sku
              ),
          },
          { title: "Цена", render: (_, row) => `${row.unit_price} ${row.currency}` },
          {
            title: "Наличие",
            render: (_, row) =>
              dayjs(row.valid_until).endOf("day").isBefore(dayjs()) ? (
                <Tag color="warning">Устарело</Tag>
              ) : (
                (row.available_quantity ?? "Неизвестно")
              ),
          },
          { title: "Действует по", dataIndex: "valid_until" },
          {
            title: "Доставка",
            render: (_, r) =>
              r.delivery_cost == null ? "Уточнить" : r.delivery_cost + " " + r.currency,
          },
          { title: "Срок", render: (_, r) => (r.lead_days == null ? "—" : r.lead_days + " дн.") },
          {
            title: "",
            render: (_, row) =>
              editable && (
                <Button type="link" onClick={() => setEditing(row)}>
                  Изменить
                </Button>
              ),
          },
        ]}
      />
      {editing && (
        <OfferForm
          offer={editing === "new" ? undefined : editing}
          onClose={() => setEditing(undefined)}
        />
      )}
      {feed && (
        <OfferFeedDialog
          close={() => setFeed(false)}
          review={(row) => {
            setDraft(row);
            setFeed(false);
          }}
        />
      )}
      {draft && <OfferForm draft={draft} onClose={() => setDraft(undefined)} />}
      {basket && <BasketComparison order={order} close={() => setBasket(false)} />}
      {comparing && <Comparison order={order} onClose={() => setComparing(false)} />}
    </Space>
  );
}
