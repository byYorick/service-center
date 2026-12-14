import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useAddOrderParts, useRemoveOrderPart } from "@/api/hooks/useOrders";
import type { OrderPart, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import { PERM_ADD_ORDER_PART, PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { hasActivePartsWorkflow } from "./orderPartsWorkflow";
import { UsedAlternativeDialog } from "./UsedAlternativeDialog";

type PartRowValues = {
  part?: number;
  warehouse?: number;
  quantity?: string;
  price?: string;
};

type PartsFormValues = {
  items: PartRowValues[];
};

export function OrderPartsPanel({ order }: { order: RepairOrder }) {
  const { hasPermission } = useAuth();
  const readonly = Boolean(order.is_readonly) || !hasPermission(PERM_ADD_ORDER_PART);
  const canViewCost = hasPermission(PERM_VIEW_COST);

  const addParts = useAddOrderParts(order.id);
  const removePart = useRemoveOrderPart(order.id);
  const [partOpen, setPartOpen] = useState(false);
  const [alternativeLine, setAlternativeLine] = useState<OrderPart>();
  const [partForm] = Form.useForm<PartsFormValues>();
  const partColumns: ColumnsType<OrderPart> = [
    {
      title: "Артикул",
      dataIndex: "part_article",
      key: "part_article",
      render: (v: string, row) => (
        <Space size={4}>
          <span>{v}</span>
          {row.is_consignment ? <Tag color="orange">Давальческая</Tag> : null}
          {row.reservation != null && <Tag color="blue">Из резерва</Tag>}
          {row.alternative != null && <Tag color="geekblue">Аналог</Tag>}
        </Space>
      ),
    },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Цена",
      dataIndex: "price",
      key: "price",
      render: (v: string, row) =>
        row.is_consignment ? (
          <Typography.Text type="secondary">{formatMoney("0.00")} · не в сумме</Typography.Text>
        ) : (
          formatMoney(v)
        ),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null, row: OrderPart) =>
              row.is_consignment ? formatMoney("0.00") : v != null ? formatMoney(v) : "—",
          } satisfies ColumnsType<OrderPart>[number],
        ]
      : []),
    {
      title: "Сумма",
      dataIndex: "line_total",
      key: "line_total",
      render: (v: string, row) =>
        row.is_consignment ? (
          <Typography.Text type="secondary">{formatMoney("0.00")}</Typography.Text>
        ) : (
          formatMoney(v)
        ),
    },
    {
      title: "",
      key: "actions",
      render: (_, row) =>
        !readonly ? (
          <Button type="link" size="small" onClick={() => setAlternativeLine(row)}>
            {row.alternative == null ? "Отметить аналог" : "Уточнить аналог"}
          </Button>
        ) : null,
    },
    {
      title: "",
      key: "remove",
      render: (_, row) =>
        readonly || (row.reservation != null && order && !hasActivePartsWorkflow(order)) ? null : (
          <Popconfirm
            title={
              row.reservation != null
                ? "Вернуть деталь в зону ремонта?"
                : "Вернуть запчасть на склад?"
            }
            onConfirm={async () => {
              try {
                await removePart.mutateAsync(row.id);
                notification.success({ message: "Запчасть возвращена" });
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить позицию"),
                });
              }
            }}
          >
            <Button type="link" danger size="small">
              Удалить
            </Button>
          </Popconfirm>
        ),
    },
  ];

  return (
    <>
      {" "}
      <Card
        title="Запчасти"
        size="small"
        extra={
          readonly ? null : (
            <Button
              type="link"
              onClick={() => {
                partForm.setFieldsValue({
                  items: [{ quantity: "1" }],
                });
                setPartOpen(true);
              }}
            >
              Добавить
            </Button>
          )
        }
      >
        <Table<OrderPart>
          size="small"
          scroll={{ x: "max-content" }}
          rowKey="id"
          columns={partColumns}
          dataSource={order.parts}
          pagination={false}
          locale={{ emptyText: "Запчасти не списаны" }}
          rowClassName={(row) => (row.is_consignment ? "order-part-consignment" : "")}
        />
        {order.parts.some((p) => p.is_consignment) ? (
          <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
            Давальческие позиции справочные: цена 0, в сумму и маржу заказа не входят (BR-11).
          </Typography.Paragraph>
        ) : null}
      </Card>
      <Modal
        title="Списать запчасти"
        open={partOpen}
        onCancel={() => {
          setPartOpen(false);
          partForm.resetFields();
        }}
        onOk={() => partForm.submit()}
        confirmLoading={addParts.isPending}
        width={920}
        okText="Списать"
        cancelText="Отмена"
        destroyOnHidden
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Несколько строк одним сохранением. Списание FIFO по номенклатуре на складе сервиса."
        />
        <Form<PartsFormValues>
          form={partForm}
          layout="vertical"
          initialValues={{ items: [{ quantity: "1" }] }}
          onFinish={async (values) => {
            const items = (values.items ?? [])
              .filter((row) => row.part != null && row.warehouse != null && row.quantity)
              .map((row) => ({
                part: row.part!,
                warehouse: row.warehouse!,
                quantity: String(row.quantity),
                price: row.price || undefined,
              }));
            if (items.length === 0) {
              notification.error({ message: "Добавьте хотя бы одну строку" });
              return;
            }
            try {
              await addParts.mutateAsync(items);
              notification.success({
                message:
                  items.length === 1
                    ? "Запчасть списана в заказ"
                    : `Списано позиций: ${items.length}`,
              });
              setPartOpen(false);
              partForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(partForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось списать запчасти"),
              });
            }
          }}
        >
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "minmax(180px, 2fr) minmax(160px, 1.5fr) 100px 120px 36px",
                    gap: 8,
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Номенклатура</span>
                  <span>Склад</span>
                  <span>Кол-во</span>
                  <span>Цена</span>
                  <span />
                </div>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns:
                        "minmax(180px, 2fr) minmax(160px, 1.5fr) 100px 120px 36px",
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    <Form.Item
                      name={[field.name, "part"]}
                      rules={[{ required: true, message: "Укажите" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <EntitySelect entity="part" placeholder="Номенклатура" />
                    </Form.Item>
                    <Form.Item
                      name={[field.name, "warehouse"]}
                      rules={[{ required: true, message: "Склад" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <EntitySelect
                        entity="warehouse"
                        params={{ kind: "service_main" }}
                        placeholder="Склад"
                      />
                    </Form.Item>
                    <Form.Item
                      name={[field.name, "quantity"]}
                      rules={[{ required: true, message: "Кол-во" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input />
                    </Form.Item>
                    <Form.Item name={[field.name, "price"]} style={{ marginBottom: 0 }}>
                      <Input placeholder="из партии" />
                    </Form.Item>
                    <Button
                      type="text"
                      danger
                      icon={<DeleteOutlined />}
                      disabled={fields.length <= 1}
                      onClick={() => remove(field.name)}
                      aria-label="Удалить строку"
                    />
                  </div>
                ))}
                <Button
                  type="dashed"
                  icon={<PlusOutlined />}
                  block
                  onClick={() => add({ quantity: "1" })}
                >
                  Добавить строку
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Modal>
      {alternativeLine && order && (
        <UsedAlternativeDialog
          order={order.id}
          board={order.board_revision}
          line={alternativeLine}
          close={() => setAlternativeLine(undefined)}
        />
      )}
    </>
  );
}
