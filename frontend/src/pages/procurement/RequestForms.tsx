import { Button, Col, Form, Input, Modal, Row, Select, Space, Typography } from "antd";
import Decimal from "decimal.js";
import { useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  type Deficit,
  type ReceiptWrite,
  type Request,
  type RequestWrite,
  useCreateReceipt,
  useProcurementList,
  useProcurementNeeds,
  usePurchaseRequestMutation,
} from "@/api/hooks/useProcurement";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";

function RequestLine({
  index,
  supplier,
  remove,
}: {
  index: number;
  supplier?: number;
  remove: () => void;
}) {
  const form = Form.useFormInstance<RequestWrite>();
  const part = Form.useWatch(["items", index, "part"], form) as number | undefined;
  const needs = useProcurementNeeds(part);
  const offers = useProcurementList(
    "/supplier-offers/",
    { part, supplier, page_size: 100 },
    Boolean(part && supplier),
  );
  return (
    <Row gutter={[12, 0]}>
      <Col xs={24} md={8}>
        <Form.Item name={[index, "part"]} label="Номенклатура" rules={[{ required: true }]}>
          <EntitySelect
            entity="part"
            onChange={() => {
              form.setFieldValue(["items", index, "requirement"], undefined);
              form.setFieldValue(["items", index, "offer"], undefined);
            }}
          />
        </Form.Item>
      </Col>
      <Col xs={12} md={4}>
        <Form.Item name={[index, "quantity"]} label="Количество" rules={[{ required: true }]}>
          <Input inputMode="decimal" />
        </Form.Item>
      </Col>
      <Col xs={12} md={12}>
        <Form.Item name={[index, "requirement"]} label="Потребность заказа">
          <Select
            allowClear
            disabled={!part}
            options={needs.data?.map((row) => ({
              value: row.id,
              label: `${row.order_number} · ${row.remaining} к обеспечению`,
            }))}
          />
        </Form.Item>
      </Col>
      <Col xs={24} md={20}>
        <Form.Item name={[index, "offer"]} label="Предложение поставщика">
          <Select
            allowClear
            disabled={!part || !supplier}
            options={offers.data?.results.map((offer) => ({
              value: offer.id,
              label: `${offer.vendor_sku} · ${offer.unit_price} ${offer.currency ?? "RUB"}`,
            }))}
          />
        </Form.Item>
      </Col>
      <Col xs={24} md={4}>
        <Button type="link" danger onClick={remove}>
          Убрать
        </Button>
      </Col>
    </Row>
  );
}

export function RequestForm({
  seed,
  onClose,
  onCreated,
}: {
  seed?: Pick<Deficit, "part" | "suggested">;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [form] = Form.useForm<RequestWrite>();
  const supplier = Form.useWatch("supplier", form);
  const request = usePurchaseRequestMutation();
  return (
    <Modal
      open
      width={760}
      title="Новая заявка на закупку"
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Создать заявку"
      cancelText="Отмена"
      confirmLoading={request.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          comment: "",
          items: [{ part: seed?.part, quantity: seed?.suggested ?? "1" }],
        }}
        onFinish={async (payload) => {
          try {
            await request.mutateAsync({ action: "create", payload });
            notification.success({ message: "Черновик заявки создан" });
            onCreated();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось создать заявку") });
          }
        }}
      >
        <Row gutter={12}>
          <Col xs={24} sm={14}>
            <Form.Item name="supplier" label="Поставщик" rules={[{ required: true }]}>
              <EntitySelect
                entity="supplier"
                onChange={() => {
                  const lines = form.getFieldValue("items") as RequestWrite["items"] | undefined;
                  form.setFieldValue(
                    "items",
                    lines?.map((item) => ({ ...item, offer: undefined })),
                  );
                }}
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={10}>
            <Form.Item name="expected_on" label="Ожидаемая дата" rules={[{ required: true }]}>
              <Input type="date" />
            </Form.Item>
          </Col>
        </Row>
        <Form.List name="items">
          {(rows, { add, remove }) => (
            <Space direction="vertical" style={{ width: "100%" }}>
              {rows.map((row) => (
                <RequestLine
                  key={row.key}
                  index={row.name}
                  supplier={supplier}
                  remove={() => remove(row.name)}
                />
              ))}
              <Button onClick={() => add({ quantity: "1" })}>Добавить позицию</Button>
            </Space>
          )}
        </Form.List>
        <Form.Item name="comment" label="Комментарий" style={{ marginTop: 16 }}>
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function ReceiptForm({ request, onClose }: { request: Request; onClose: () => void }) {
  const [form] = Form.useForm<ReceiptWrite>();
  const navigate = useNavigate();
  const receipt = useCreateReceipt();
  const items = request.items
    .map((row) => ({
      row,
      left: new Decimal(row.quantity).minus(row.received).minus(row.drafted),
    }))
    .filter((item) => item.left.greaterThan(0));
  return (
    <Modal
      open
      width={640}
      title={`Фактический приход по заявке №${request.id}`}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Создать черновик прихода"
      cancelText="Отмена"
      confirmLoading={receipt.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          document_number: "",
          comment: "",
          items: items.map(({ row, left }) => ({
            item: row.id,
            quantity: left.toFixed(),
            unit_cost: row.quoted_currency === "RUB" ? row.quoted_price : undefined,
          })),
        }}
        onFinish={async (data) => {
          const selected = data.items.filter(
            (row) => row.quantity && !new Decimal(row.quantity).isZero(),
          );
          if (!selected.length) {
            notification.error({ message: "Укажите количество хотя бы для одной позиции" });
            return;
          }
          try {
            const purchase = await receipt.mutateAsync({
              id: request.id,
              data: {
                ...data,
                items: selected.map((row) => ({ ...row, unit_cost: row.unit_cost || null })),
              },
            });
            navigate(`/purchases/${purchase.id}`);
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось создать приход") });
          }
        }}
      >
        <Form.Item name="document_number" label="Номер документа поставщика">
          <Input maxLength={64} />
        </Form.Item>
        {items.map(({ row, left }, index) => (
          <Row key={row.id} gutter={12}>
            <Col span={24}>
              <Typography.Text strong>
                {row.part_article} · {row.part_name}
              </Typography.Text>
              <Form.Item name={["items", index, "item"]} hidden>
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name={["items", index, "quantity"]}
                label={`Получено, до ${left.toFixed()}`}
                rules={[
                  {
                    pattern: /^\d+(?:\.\d{1,3})?$/,
                    message: "Введите количество, до трёх знаков после точки",
                  },
                ]}
              >
                <Input inputMode="decimal" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name={["items", index, "unit_cost"]} label="Себестоимость, ₽">
                <Input inputMode="decimal" />
              </Form.Item>
            </Col>
          </Row>
        ))}
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
