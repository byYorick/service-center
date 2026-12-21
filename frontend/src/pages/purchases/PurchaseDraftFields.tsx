import { Button, Col, Form, Input, Row, Select, Table } from "antd";
import { useState, type Dispatch, type SetStateAction } from "react";
import type { LotCondition, PurchaseItemWrite } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { LOT_CONDITION_LABELS, LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

export function PurchaseHeaderFields() {
  return (
    <Row gutter={16}>
      <Col xs={24} md={8}>
        <Form.Item
          name="supplier"
          label="Поставщик"
          rules={[{ required: true, message: "Укажите поставщика" }]}
        >
          <EntitySelect entity="supplier" />
        </Form.Item>
      </Col>
      <Col xs={24} md={8}>
        <Form.Item name="date" label="Дата">
          <Input type="date" />
        </Form.Item>
      </Col>
      <Col xs={24} md={8}>
        <Form.Item name="document_number" label="Номер документа поставщика">
          <Input />
        </Form.Item>
      </Col>
      <Col span={24}>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
      </Col>
    </Row>
  );
}

type LinesProps = {
  items: PurchaseItemWrite[];
  setItems: Dispatch<SetStateAction<PurchaseItemWrite[]>>;
  initialLabels?: Record<number, string>;
  showCost: boolean;
};
export function PurchaseDraftLines({ items, setItems, initialLabels = {}, showCost }: LinesProps) {
  const [addForm] = Form.useForm<PurchaseItemWrite>();
  const [partLabels, setPartLabels] = useState<Record<number, string>>({});
  return (
    <>
      <Table
        scroll={{ x: "max-content" }}
        rowKey={(_, index) => String(index)}
        size="middle"
        pagination={false}
        dataSource={items}
        locale={{ emptyText: "Добавьте позиции ниже" }}
        columns={[
          {
            title: "Номенклатура",
            key: "part",
            render: (_, row) => partLabels[row.part] ?? initialLabels[row.part] ?? `#${row.part}`,
          },
          {
            title: "Состояние",
            dataIndex: "condition",
            render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
          },
          {
            title: "Кол-во",
            dataIndex: "quantity",
            render: (v: string) => formatQuantity(v),
          },
          ...(showCost
            ? [
                {
                  title: "Себестоимость",
                  dataIndex: "unit_cost",
                  render: (value: string) => formatMoney(value),
                },
              ]
            : []),
          {
            title: "Цена продажи",
            dataIndex: "sale_price",
            render: (v: string | null | undefined) => (v ? formatMoney(v) : "—"),
          },
          {
            title: "Заказ",
            dataIndex: "reserved_for_order",
            render: (v: number | null | undefined) => (v != null ? `#${v}` : "—"),
          },
          {
            title: "",
            key: "remove",
            width: 80,
            render: (_, __, index) => (
              <Button
                type="link"
                danger
                size="small"
                onClick={() => setItems((prev) => prev.filter((_, i) => i !== index))}
              >
                Удалить
              </Button>
            ),
          },
        ]}
      />

      <Form
        form={addForm}
        layout="inline"
        initialValues={{ condition: "new", quantity: "1", unit_cost: "0" }}
        onFinish={(values) => {
          setItems((prev) => [
            ...prev,
            {
              ...values,
              sale_price: values.sale_price || null,
              reserved_for_order: values.reserved_for_order ?? null,
            },
          ]);
          addForm.resetFields();
        }}
      >
        <Form.Item
          name="part"
          rules={[{ required: true, message: "Номенклатура" }]}
          style={{ minWidth: 260 }}
        >
          <EntitySelect
            entity="part"
            onChange={(id, option) => {
              if (id != null && option) setPartLabels((prev) => ({ ...prev, [id]: option.label }));
            }}
          />
        </Form.Item>
        <Form.Item name="condition" rules={[{ required: true }]}>
          <Select options={LOT_CONDITION_OPTIONS} style={{ width: 160 }} />
        </Form.Item>
        <Form.Item name="quantity" rules={[{ required: true, message: "Кол-во" }]}>
          <Input placeholder="Кол-во" style={{ width: 100 }} />
        </Form.Item>
        <Form.Item name="unit_cost" rules={[{ required: true, message: "Себестоимость" }]}>
          <Input placeholder="Себест." style={{ width: 120 }} />
        </Form.Item>
        <Form.Item name="sale_price">
          <Input placeholder="Цена продажи" style={{ width: 120 }} />
        </Form.Item>
        <Form.Item name="reserved_for_order" style={{ width: 240 }}>
          <EntitySelect
            entity="order"
            placeholder="Заказ-наряд"
            params={{ status_group: "open" }}
          />
        </Form.Item>
        <Form.Item>
          <Button type="dashed" htmlType="submit">
            Добавить
          </Button>
        </Form.Item>
      </Form>
    </>
  );
}
