import { Button, Col, Form, Input, Row, Select, Space, Table, Typography } from "antd";
import { notification } from "@/shared/feedback";
import dayjs from "dayjs";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreatePurchase } from "@/api/hooks/usePurchases";
import type { LotCondition, PurchaseItemWrite } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { LOT_CONDITION_LABELS, LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { PERM_ADD_PURCHASE } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import type { HeaderFormValues, AddLineValues } from "./purchaseForms";
export function NewPurchasePage() {
  const navigate = useNavigate();
  const createPurchase = useCreatePurchase();
  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [addForm] = Form.useForm<AddLineValues>();
  const [items, setItems] = useState<PurchaseItemWrite[]>([]);
  const [partLabels, setPartLabels] = useState<Record<number, string>>({});

  const onCreate = async () => {
    try {
      const header = await headerForm.validateFields();
      if (items.length === 0) {
        notification.error({ message: "Добавьте хотя бы одну позицию" });
        return;
      }
      const created = await createPurchase.mutateAsync({
        supplier: header.supplier,
        date: header.date || undefined,
        document_number: header.document_number || "",
        comment: header.comment || "",
        items,
      });
      notification.success({ message: "Черновик создан" });
      navigate(`/purchases/${created.id}`, { replace: true });
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось создать закупку"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Новая закупка
        </Typography.Title>
        <Link to="/purchases">← К списку</Link>
      </Space>

      <Form
        form={headerForm}
        layout="vertical"
        initialValues={{ date: dayjs().format("YYYY-MM-DD") }}
      >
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
      </Form>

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
            render: (_, row) => partLabels[row.part] ?? `#${row.part}`,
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
          { title: "Себестоимость", dataIndex: "unit_cost" },
          {
            title: "Цена продажи",
            dataIndex: "sale_price",
            render: (v: string | null | undefined) => v ?? "—",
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
              part: values.part,
              condition: values.condition,
              quantity: values.quantity,
              unit_cost: values.unit_cost,
              sale_price: values.sale_price || null,
              reserved_for_order: values.reserved_for_order ?? null,
            },
          ]);
          addForm.resetFields(["part", "sale_price", "reserved_for_order"]);
          addForm.setFieldsValue({ condition: "new", quantity: "1", unit_cost: "0" });
        }}
      >
        <Form.Item
          name="part"
          rules={[{ required: true, message: "Номенклатура" }]}
          style={{ minWidth: 260 }}
        >
          <EntitySelect
            entity="part"
            onChange={(id) => {
              if (id == null) {
                return;
              }
              // Подпись берём из текущего значения Select через DOM недоступно —
              // оставляем id; после сохранения сервер вернёт article/name.
              setPartLabels((prev) => ({ ...prev, [id]: prev[id] ?? `Позиция #${id}` }));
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

      <Space>
        <RoleGate permission={PERM_ADD_PURCHASE}>
          <Button type="primary" loading={createPurchase.isPending} onClick={() => void onCreate()}>
            Создать черновик
          </Button>
        </RoleGate>
      </Space>
    </Space>
  );
}
