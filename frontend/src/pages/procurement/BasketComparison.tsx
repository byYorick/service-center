import { Alert, Button, Form, InputNumber, Modal, Space, Table, Tag, Typography } from "antd";
import { getApiErrorDetail } from "@/api/errors";
import {
  useBasketComparison,
  type BasketQuote,
  type BasketRequest,
} from "@/api/hooks/useBasketComparison";
import { EntitySelect } from "@/components/EntitySelect";
import { formatQuantity } from "@/shared/quantity";

const AVAILABILITY = { enough: "Достаточно", shortfall: "Не хватает", unknown: "Неизвестно" };

export function BasketComparison({ close }: { close: () => void }) {
  const result = useBasketComparison();
  const currencies = Array.from(new Set(result.data?.map((row) => row.currency)));
  return (
    <Modal title="Сравнить корзину" open width={960} onCancel={close} footer={null}>
      <Form<BasketRequest>
        layout="vertical"
        initialValues={{ items: [{ quantity: "1" }] }}
        onFinish={(fields) => result.mutate(fields)}
      >
        <Form.List name="items">
          {(fields, { add, remove }) => (
            <>
              {fields.map((field) => (
                <Space key={field.key} align="baseline" wrap>
                  <Form.Item
                    label="Запчасть"
                    name={[field.name, "part"]}
                    rules={[{ required: true }]}
                  >
                    <EntitySelect entity="part" />
                  </Form.Item>
                  <Form.Item
                    label="Количество"
                    name={[field.name, "quantity"]}
                    rules={[{ required: true }]}
                  >
                    <InputNumber stringMode min="0.001" precision={3} />
                  </Form.Item>
                  <Button onClick={() => remove(field.name)} disabled={fields.length <= 1}>
                    Убрать строку
                  </Button>
                </Space>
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
      {currencies.map((currency) => (
        <Table<BasketQuote>
          key={currency}
          rowKey="supplier"
          size="small"
          title={() => currency}
          dataSource={result.data?.filter((row) => row.currency === currency)}
          scroll={{ x: 650 }}
          expandable={{
            expandedRowRender: (row) => (
              <Table
                rowKey="offer"
                size="small"
                pagination={false}
                dataSource={row.lines}
                columns={[
                  { title: "Артикул", dataIndex: "part_article" },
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
                row.at_risk && (
                  <Tag color="warning">
                    {row.missing.length
                      ? `Нет предложений для ${row.missing.length} поз.`
                      : "Уточнить наличие"}
                  </Tag>
                ),
            },
          ]}
        />
      ))}
    </Modal>
  );
}
