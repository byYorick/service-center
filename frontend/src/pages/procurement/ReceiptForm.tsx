import {
  Alert,
  Button,
  Card,
  Col,
  Flex,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Typography,
} from "antd";
import Decimal from "decimal.js";
import dayjs from "dayjs";
import { useNavigate } from "react-router-dom";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { type Request, type ReceiptWrite, useCreateReceipt } from "@/api/hooks/useProcurement";
import { LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";
import { notification } from "@/shared/feedback";
import { left, moneyRule, normalize } from "./supply";

const validQty = /^\d{1,9}(?:\.\d{1,3})?$/;
type Line = Request["items"][number];
function sale(cost?: string, percent = "50") {
  return cost &&
    moneyRule.pattern.test(cost) &&
    new Decimal(cost).gt(0) &&
    /^\d{1,5}(?:\.\d{1,2})?$/.test(percent)
    ? new Decimal(cost)
        .times(new Decimal(percent).plus(100))
        .div(100)
        .toFixed(2, Decimal.ROUND_HALF_UP)
    : "";
}
function ReceiptLine({ row, i }: { row: Line; i: number }) {
  const form = Form.useFormInstance<ReceiptWrite>();
  const line = Form.useWatch((data: ReceiptWrite) => data.items?.[i], form);
  const [markup, setMarkup] = useState("50");
  const [manual, setManual] = useState(false);
  const amount = left(row);
  const receiving = Boolean(
    line?.quantity && validQty.test(line.quantity) && new Decimal(line.quantity).gt(0),
  );
  const field = (key: string) => ["items", i, key];
  function price(cost: string, percent: string) {
    form.setFieldValue(["items", i, "sale_price"], sale(cost, percent));
  }
  const cap = Decimal.max("0", new Decimal(row.coverage).minus(row.received));
  return (
    <Card size="small">
      <Typography.Text strong>
        {row.part_article} · {row.part_name}
      </Typography.Text>
      <Flex wrap gap="small">
        <span>
          План {formatQuantity(row.quantity)} {row.unit}
        </span>
        <span>Принято {formatQuantity(row.received)}</span>
        <span>В черновиках {formatQuantity(row.drafted)}</span>
        {row.quoted_price && (
          <span>
            Предложение {row.quoted_price} {row.quoted_currency}
          </span>
        )}
      </Flex>
      <Form.Item name={field("item")} hidden>
        <Input />
      </Form.Item>
      <Row gutter={12}>
        <Col xs={24} sm={8}>
          <Form.Item
            name={field("quantity")}
            label={"Получено, до " + amount.toFixed()}
            normalize={normalize}
            rules={[
              { pattern: validQty, message: "До 3 знаков после запятой" },
              {
                validator: (_, v: string) =>
                  v && validQty.test(v) && amount.lt(v)
                    ? Promise.reject(new Error("Больше остатка заявки"))
                    : Promise.resolve(),
              },
            ]}
          >
            <Input inputMode="decimal" placeholder="0" allowClear />
          </Form.Item>
        </Col>
        <Col xs={12} sm={8}>
          <Form.Item name={field("condition")} label="Состояние">
            <Select disabled={!receiving} options={LOT_CONDITION_OPTIONS} />
          </Form.Item>
        </Col>
        <Col xs={12} sm={8}>
          <Form.Item
            name={field("unit_cost")}
            normalize={normalize}
            label="Себестоимость, ₽"
            rules={
              receiving ? [{ required: true, message: "Введите цену в рублях" }, moneyRule] : []
            }
          >
            <Input
              inputMode="decimal"
              disabled={!receiving}
              onChange={(e) => {
                if (!manual) price(normalize(e.target.value), markup);
              }}
            />
          </Form.Item>
        </Col>
        <Col xs={12} sm={8}>
          <Form.Item
            label="Наценка, %"
            validateStatus={
              !manual && receiving && !/^\d{1,5}(?:\.\d{1,2})?$/.test(markup) ? "error" : undefined
            }
          >
            <Input
              aria-label="Наценка"
              inputMode="decimal"
              value={markup}
              disabled={!receiving || manual}
              onChange={(e) => {
                const next = normalize(e.target.value);
                setMarkup(next);
                price(line?.unit_cost ?? "", next);
              }}
            />
          </Form.Item>
        </Col>
        <Col xs={12} sm={8}>
          <Form.Item
            label="Цена продажи, ₽"
            name={field("sale_price")}
            normalize={normalize}
            rules={
              receiving
                ? [
                    moneyRule,
                    {
                      validator: () =>
                        !manual && !/^\d{1,5}(?:\.\d{1,2})?$/.test(markup)
                          ? Promise.reject(new Error("Проверьте процент наценки"))
                          : Promise.resolve(),
                    },
                  ]
                : []
            }
          >
            <Input
              disabled={!receiving}
              inputMode="decimal"
              placeholder="Из карточки"
              onChange={() => setManual(true)}
            />
          </Form.Item>
        </Col>
        <Col xs={24} sm={8}>
          <Form.Item label="Поставка">
            <Space wrap>
              <Button
                size="small"
                onClick={() =>
                  form.setFieldValue(["items", i, "quantity"], receiving ? "0" : amount.toFixed())
                }
              >
                {receiving ? "Пропустить" : "Принять остаток"}
              </Button>
              {manual && (
                <Button
                  size="small"
                  onClick={() => {
                    setManual(false);
                    setMarkup("50");
                    price(line?.unit_cost ?? "", "50");
                  }}
                >
                  Вернуть 50%
                </Button>
              )}
            </Space>
          </Form.Item>
        </Col>
      </Row>
      {receiving && row.order_id && (
        <Alert
          type="info"
          message={
            "Заказ " +
            row.order_number +
            " · при проведении в резерв до " +
            Decimal.min(cap, line.quantity).toFixed() +
            " " +
            row.unit +
            " в пределах открытой потребности."
          }
        />
      )}
    </Card>
  );
}
export function ReceiptForm({ request, onClose }: { request: Request; onClose: () => void }) {
  const [form] = Form.useForm<ReceiptWrite>();
  const navigate = useNavigate();
  const receipt = useCreateReceipt();
  const items = request.items.filter((item) => left(item).gt(0));
  const rows = Form.useWatch("items", form) ?? [];
  const total = rows.reduce(
    (sum, row) =>
      row?.quantity &&
      validQty.test(row.quantity) &&
      row.unit_cost &&
      moneyRule.pattern.test(row.unit_cost)
        ? sum.plus(new Decimal(row.quantity).times(row.unit_cost))
        : sum,
    new Decimal("0"),
  );
  return (
    <Modal
      open
      width={790}
      title={"Фактический приход по заявке №" + request.id}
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
          date: dayjs().format("YYYY-MM-DD"),
          document_number: "",
          comment: "",
          items: items.map((row) => {
            const cost = row.quoted_currency === "RUB" ? row.quoted_price : undefined;
            return {
              item: row.id,
              quantity: left(row).toFixed(),
              unit_cost: cost,
              condition: "new",
              sale_price: sale(cost ?? ""),
            };
          }),
        }}
        onFinish={async (data) => {
          const selected = data.items.filter(
            (row) => row.quantity && new Decimal(row.quantity).gt(0),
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
                items: selected.map((row) => ({ ...row, sale_price: row.sale_price || null })),
              },
            });
            navigate("/purchases/" + purchase.id);
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error) });
          }
        }}
      >
        <Flex vertical gap="small">
          <Alert
            type="info"
            message={
              request.supplier_name +
              " · укажите только фактически полученное. Для пропуска поставьте 0."
            }
            description="Склад, резерв и касса изменятся после проведения закупки. Укажите себестоимость единицы в рублях с учётом доставки."
          />
          <Row gutter={12}>
            <Col xs={24} sm={10}>
              <Form.Item label="Дата поступления" name="date" rules={[{ required: true }]}>
                <Input type="date" />
              </Form.Item>
            </Col>
            <Col xs={24} sm={14}>
              <Form.Item label="Номер документа поставщика" name="document_number">
                <Input maxLength={64} />
              </Form.Item>
            </Col>
          </Row>
          {items.map((row, i) => (
            <ReceiptLine key={row.id} row={row} i={i} />
          ))}
          <Typography.Text strong>
            Предварительно по заполненным строкам{" "}
            {formatMoney(total.toFixed(2, Decimal.ROUND_HALF_UP))}
          </Typography.Text>
          <Form.Item name="comment" label="Комментарий">
            <Input.TextArea rows={2} maxLength={1000} />
          </Form.Item>
        </Flex>
      </Form>
    </Modal>
  );
}
