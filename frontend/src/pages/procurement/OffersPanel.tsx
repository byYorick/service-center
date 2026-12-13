import {
  Alert,
  Button,
  Col,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Table,
  Tag,
} from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import type { OfferFeedCandidate } from "@/api/hooks/useIntegrationPreview";
import { getApiErrorDetail } from "@/api/errors";
import {
  type SupplierOffer,
  useOfferComparison,
  useProcurementList,
  useSaveOffer,
} from "@/api/hooks/useProcurement";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";

import { BasketComparison } from "./BasketComparison";
import { OfferFeedDialog } from "./OfferFeedDialog";

const CURRENCIES = ["RUB", "USD", "EUR", "CNY"];
const AVAILABILITY = { enough: "Достаточно", shortfall: "Не хватает", unknown: "Неизвестно" };

function OfferForm({
  offer,
  draft,
  onClose,
}: {
  offer?: SupplierOffer;
  draft?: OfferFeedCandidate;
  onClose: () => void;
}) {
  const [form] = Form.useForm<SupplierOffer>();
  const save = useSaveOffer();
  return (
    <Modal
      title={offer ? "Предложение поставщика" : "Новое предложение"}
      width={720}
      open
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={
          offer ??
          draft ?? { currency: "RUB", pack_size: "1", minimum_quantity: "1", order_multiple: "1" }
        }
        onFinish={async (data) => {
          try {
            await save.mutateAsync({
              id: offer?.id,
              data: {
                ...data,
                delivery_cost: data.delivery_cost || null,
                available_quantity: data.available_quantity || null,
                lead_days: data.lead_days ?? null,
              },
            });
            onClose();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить предложение"),
            });
          }
        }}
      >
        {(offer?.observed_at || draft?.observed_at) && (
          <Form.Item name="observed_at" hidden>
            <Input />
          </Form.Item>
        )}
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <Form.Item name="supplier" label="Поставщик" rules={[{ required: true }]}>
              <EntitySelect entity="supplier" />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="part" label="Номенклатура" rules={[{ required: true }]}>
              <EntitySelect entity="part" />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="vendor_sku" label="Артикул поставщика" rules={[{ required: true }]}>
              <Input maxLength={128} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="url" label="Страница товара">
              <Input type="url" maxLength={500} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="unit_price" label="Цена за единицу" rules={[{ required: true }]}>
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="currency" label="Валюта" rules={[{ required: true }]}>
              <Select options={CURRENCIES.map((value) => ({ value }))} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="delivery_cost" label="Доставка">
              <Input inputMode="decimal" placeholder="Неизвестно" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="pack_size" label="Упаковка">
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="minimum_quantity" label="Мин. заказ">
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="order_multiple" label="Кратность">
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="available_quantity" label="Наличие">
              <Input inputMode="decimal" placeholder="Неизвестно" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="lead_days" label="Срок, дней">
              <InputNumber min={0} precision={0} style={{ width: "100%" }} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="valid_until" label="Действует по" rules={[{ required: true }]}>
              <Input type="date" />
            </Form.Item>
          </Col>
          <Col span={24}>
            <Form.Item name="source" label="Источник данных" rules={[{ required: true }]}>
              <Input maxLength={255} />
            </Form.Item>
          </Col>
        </Row>
      </Form>
    </Modal>
  );
}

function Comparison({ onClose }: { onClose: () => void }) {
  const [query, setQuery] = useState<{ part: number; quantity: string }>();
  const quotes = useOfferComparison(query?.part, query?.quantity);
  return (
    <Modal title="Сравнить предложения" open width={880} footer={null} onCancel={onClose}>
      <Form
        layout="inline"
        initialValues={{ quantity: "1" }}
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
        <Form.Item name="quantity" label="Количество" rules={[{ required: true }]}>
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
        scroll={{ x: 750 }}
        columns={[
          { title: "Поставщик", render: (_, row) => row.offer.supplier_name },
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
        ]}
      />
    </Modal>
  );
}

export function OffersPanel({ editable }: { editable: boolean }) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const list = useProcurementList("/supplier-offers/", { search, page });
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
        {editable && <Button onClick={() => setEditing("new")}>Добавить предложение</Button>}
        {editable && <Button onClick={() => setFeed(true)}>Проверить выгрузку API</Button>}
        <Button onClick={() => setBasket(true)}>Сравнить корзину</Button>
        <Button onClick={() => setComparing(true)}>Сравнить предложения</Button>
      </Space>
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<SupplierOffer>
        rowKey="id"
        dataSource={list.data?.results}
        loading={list.isFetching}
        scroll={{ x: 960 }}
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
          { title: "Источник", dataIndex: "source" },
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
      {basket && <BasketComparison close={() => setBasket(false)} />}
      {comparing && <Comparison onClose={() => setComparing(false)} />}
    </Space>
  );
}
