import {
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
  Flex,
  Row,
  Col,
} from "antd";
import { getApiErrorDetail } from "@/api/errors";
import {
  useBasketComparison,
  type BasketQuote,
  type BasketRequest,
} from "@/api/hooks/useBasketComparison";
import { EntitySelect } from "@/components/EntitySelect";
import { formatQuantity } from "@/shared/quantity";

import dayjs from "dayjs";
import { type Deficit } from "@/api/hooks/useProcurement";
import { type RequestSeed, normalize, quantityRule } from "./supply";
const AVAILABILITY = { enough: "Достаточно", shortfall: "Не хватает", unknown: "Неизвестно" };

export function BasketComparison({
  close,
  order,
  initial,
}: {
  close: () => void;
  order?: (s: RequestSeed) => void;
  initial?: Deficit[];
}) {
  const [form] = Form.useForm<BasketRequest>();
  function choose(row: BasketQuote) {
    order?.({
      supplier: { value: row.supplier, label: row.supplier_name },
      expected:
        row.lead_days == null ? undefined : dayjs().add(row.lead_days, "day").format("YYYY-MM-DD"),
      items: row.lines.map(({ part, quantity, offer }) => ({ part, quantity, offer })),
      parts: row.lines.map((line) => ({
        value: line.part,
        label: line.part_article + " · " + line.part_name,
      })),
    });
    close();
  }
  const result = useBasketComparison();
  const currencies = Array.from(new Set(result.data?.map((row) => row.currency)));
  return (
    <Modal title="Сравнить корзину" open width={1050} onCancel={close} footer={null}>
      <Flex vertical gap="middle">
        <Form<BasketRequest>
          layout="vertical"
          form={form}
          onValuesChange={() => result.reset()}
          initialValues={{
            items: initial?.map((r) => ({
              part: r.part,
              quantity: formatQuantity(r.suggested),
            })) ?? [{ quantity: "1" }],
          }}
          onFinish={(fields) => result.mutate(fields)}
        >
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <>
                {fields.map((field) => (
                  <Row key={field.key} gutter={12} align="middle">
                    <Col xs={24} sm={12}>
                      <Form.Item
                        label="Запчасть"
                        name={[field.name, "part"]}
                        rules={[{ required: true }]}
                      >
                        <EntitySelect
                          entity="part"
                          extraOptions={initial?.map((r) => ({
                            value: r.part,
                            label: r.article + " · " + r.name,
                          }))}
                        />
                      </Form.Item>
                    </Col>
                    <Col xs={12} sm={6}>
                      <Form.Item
                        label="Количество"
                        normalize={normalize}
                        name={[field.name, "quantity"]}
                        rules={[{ required: true }, quantityRule]}
                      >
                        <Input inputMode="decimal" />
                      </Form.Item>
                    </Col>
                    <Col xs={12} sm={6}>
                      <Button onClick={() => remove(field.name)} disabled={fields.length <= 1}>
                        Убрать строку
                      </Button>
                    </Col>
                  </Row>
                ))}
                <Space wrap>
                  <Button onClick={() => add({ quantity: "1" })} disabled={fields.length >= 50}>
                    Добавить запчасть
                  </Button>
                  <Button type="primary" htmlType="submit" loading={result.isPending}>
                    Рассчитать корзины
                  </Button>
                </Space>
              </>
            )}
          </Form.List>
        </Form>
        {result.error && <Alert type="error" message={getApiErrorDetail(result.error)} />}
        {result.data?.length === 0 && <Typography.Text>Предложений по корзине нет</Typography.Text>}
        {result.data && result.data.length > 0 && (
          <Alert
            type="info"
            message="Валюты сравниваются отдельно. Одинаковая доставка учитывается один раз. Для неполных корзин и разных тарифов общий итог не рассчитывается."
          />
        )}
        {currencies.map((currency) => (
          <Table<BasketQuote>
            key={currency}
            rowKey="supplier"
            size="small"
            title={() => currency}
            dataSource={result.data?.filter((row) => row.currency === currency)}
            scroll={{ x: 890 }}
            expandable={{
              expandedRowRender: (row) => (
                <Flex vertical gap="small">
                  {row.missing.map((id) => (
                    <Typography.Text key={id} type="warning">
                      Нет предложения для строки{" "}
                      {(result.variables?.items.findIndex((i) => i.part === id) ?? -1) + 1}
                    </Typography.Text>
                  ))}
                  <Table
                    rowKey="offer"
                    size="small"
                    pagination={false}
                    dataSource={row.lines}
                    columns={[
                      { title: "Деталь", render: (_, r) => r.part_article + " · " + r.part_name },
                      {
                        title: "Нужно",
                        render: (_, r) => formatQuantity(r.required) + " " + r.unit,
                      },
                      { title: "Стоимость", dataIndex: "goods_total" },
                      { title: "Артикул поставщика", dataIndex: "vendor_sku" },
                      {
                        title: "С учётом упаковки",
                        render: (_, item) => formatQuantity(item.quantity),
                      },
                      {
                        title: "Наличие",
                        render: (_, item) =>
                          item.fresh ? AVAILABILITY[item.availability] : "Устарело",
                      },
                    ]}
                  />
                </Flex>
              ),
            }}
            columns={[
              { title: "Поставщик", dataIndex: "supplier_name" },
              { title: "Товар", dataIndex: "goods_total" },
              { title: "Доставка", render: (_, row) => row.delivery_cost ?? "Неизвестно" },
              { title: "Итого", render: (_, row) => row.total ?? "—" },
              { title: "Срок, дней", render: (_, row) => row.lead_days ?? "—" },
              {
                title: "Комплектность",
                render: (_, row) =>
                  !row.at_risk ? (
                    <Tag color="green">В наличии</Tag>
                  ) : (
                    <Tag color="warning">
                      {row.missing.length
                        ? `Нет предложений для ${row.missing.length} поз.`
                        : "Уточнить наличие"}
                    </Tag>
                  ),
              },
              {
                title: "",
                render: (_, row) =>
                  order && (
                    <Button
                      disabled={!!row.missing.length || row.lines.some((l) => !l.fresh)}
                      onClick={() => choose(row)}
                    >
                      В заявку
                    </Button>
                  ),
              },
            ]}
          />
        ))}
      </Flex>
    </Modal>
  );
}
