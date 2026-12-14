import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { useAuth } from "@/auth/useAuth";
import { getApiErrorDetail } from "@/api/errors";
import { useAddOrderWorks, useRemoveOrderWork } from "@/api/hooks/useOrders";
import { useWorkTypes } from "@/api/hooks/useWorkTypes";
import type { OrderWork, RepairOrder } from "@/api/types";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

type WorkRowValues = {
  work_type?: number;
  quantity?: string;
  price?: string;
  discount?: string;
  duration_minutes?: number;
};

type WorksFormValues = {
  items: WorkRowValues[];
};

export function OrderWorksPanel({ order }: { order: RepairOrder }) {
  const { hasPermission } = useAuth();
  const readonly = Boolean(order.is_readonly) || !hasPermission("orders.add_orderwork");

  const addWorks = useAddOrderWorks(order.id);
  const removeWork = useRemoveOrderWork(order.id);
  const [workOpen, setWorkOpen] = useState(false);
  const [workForm] = Form.useForm<WorksFormValues>();
  const workTypesQuery = useWorkTypes({ is_active: true, page_size: 200 }, workOpen);
  const workColumns: ColumnsType<OrderWork> = [
    { title: "Работа", dataIndex: "work_type_name", key: "work_type_name" },
    {
      title: "Минуты",
      dataIndex: "duration_minutes",
      render: (value: number | null) => value ?? "—",
    },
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
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Скидка",
      dataIndex: "discount",
      key: "discount",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Сумма",
      dataIndex: "line_total",
      key: "line_total",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "",
      key: "actions",
      render: (_, row) =>
        readonly ? null : (
          <Popconfirm
            title="Удалить работу?"
            onConfirm={async () => {
              try {
                await removeWork.mutateAsync(row.id);
                notification.success({ message: "Работа удалена" });
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить работу"),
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
        title="Работы"
        size="small"
        extra={
          readonly ? null : (
            <Button
              type="link"
              onClick={() => {
                workForm.setFieldsValue({
                  items: [{ quantity: "1", discount: "0.00" }],
                });
                setWorkOpen(true);
              }}
            >
              Добавить
            </Button>
          )
        }
      >
        <Table<OrderWork>
          size="small"
          scroll={{ x: "max-content" }}
          rowKey="id"
          columns={workColumns}
          dataSource={order.works}
          pagination={false}
          locale={{ emptyText: "Работы не добавлены" }}
        />
      </Card>
      <Modal
        title="Добавить работы"
        open={workOpen}
        onCancel={() => {
          setWorkOpen(false);
          workForm.resetFields();
        }}
        onOk={() => workForm.submit()}
        confirmLoading={addWorks.isPending}
        width={880}
        okText="Добавить"
        cancelText="Отмена"
        destroyOnHidden
      >
        <Form<WorksFormValues>
          form={workForm}
          layout="vertical"
          initialValues={{ items: [{ quantity: "1", discount: "0.00" }] }}
          onFinish={async (values) => {
            const items = (values.items ?? [])
              .filter((row) => row.work_type != null && row.quantity)
              .map((row) => ({
                work_type: row.work_type!,
                quantity: String(row.quantity),
                price: row.price || undefined,
                discount: row.discount || "0.00",
                duration_minutes: row.duration_minutes,
              }));
            if (items.length === 0) {
              notification.error({ message: "Добавьте хотя бы одну строку" });
              return;
            }
            try {
              await addWorks.mutateAsync(items);
              notification.success({
                message:
                  items.length === 1 ? "Работа добавлена" : `Добавлено работ: ${items.length}`,
              });
              setWorkOpen(false);
              workForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(workForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить работы"),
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
                    gridTemplateColumns: "minmax(150px, 2fr) 70px 95px 95px 80px 36px",
                    gap: 8,
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Вид работ</span>
                  <span>Кол-во</span>
                  <span>Цена</span>
                  <span>Скидка</span>
                  <span>Минуты</span>
                  <span />
                </div>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns: "minmax(150px, 2fr) 70px 95px 95px 80px 36px",
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    <Form.Item
                      name={[field.name, "work_type"]}
                      rules={[{ required: true, message: "Выберите" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Select
                        showSearch
                        optionFilterProp="label"
                        placeholder="Вид работ"
                        options={(workTypesQuery.data?.results ?? []).map((wt) => ({
                          value: wt.id,
                          label: `${wt.name} (${formatMoney(wt.price)})`,
                        }))}
                        onChange={(value) => {
                          const wt = workTypesQuery.data?.results.find((item) => item.id === value);
                          const items = workForm.getFieldValue("items") as WorkRowValues[];
                          if (wt && items[field.name] && !items[field.name]?.price) {
                            workForm.setFieldValue(["items", field.name, "price"], wt.price);
                          }
                        }}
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
                      <Input placeholder="из вида" />
                    </Form.Item>
                    <Form.Item name={[field.name, "discount"]} style={{ marginBottom: 0 }}>
                      <Input placeholder="0.00" />
                    </Form.Item>
                    <Form.Item name={[field.name, "duration_minutes"]} style={{ marginBottom: 0 }}>
                      <InputNumber
                        aria-label="Затраченное время, мин"
                        min={0}
                        max={32767}
                        precision={0}
                        style={{ width: "100%" }}
                      />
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
                  onClick={() => add({ quantity: "1", discount: "0.00" })}
                >
                  Добавить строку
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Modal>
    </>
  );
}
