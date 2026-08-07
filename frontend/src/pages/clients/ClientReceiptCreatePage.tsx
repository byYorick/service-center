import { Alert, Button, Form, Input, Select, Space, Spin, Typography, notification } from "antd";
import { MinusCircleOutlined, PlusOutlined } from "@ant-design/icons";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClient } from "@/api/hooks/useClients";
import { useCreateClientReceipt } from "@/api/hooks/useClientReceipts";
import type { ClientReceiptItemWrite, LotCondition } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import { LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { canManageClientStock } from "@/shared/permissions";

type ReceiptFormItem = {
  part?: number;
  quantity: string;
  client_unit_price?: string;
  condition?: LotCondition | string;
  note?: string;
};

type ReceiptFormValues = {
  warehouse: number;
  document_number?: string;
  date?: string;
  comment?: string;
  items: ReceiptFormItem[];
};

export function ClientReceiptCreatePage() {
  const { id } = useParams();
  const clientId = Number(id);
  const validId = Number.isFinite(clientId) && clientId > 0 ? clientId : undefined;
  const navigate = useNavigate();
  const { role } = useAuth();
  const clientQuery = useClient(validId);
  const createReceipt = useCreateClientReceipt();
  const [form] = Form.useForm<ReceiptFormValues>();

  if (!validId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор клиента" />;
  }

  if (!canManageClientStock(role)) {
    return (
      <Alert
        type="error"
        showIcon
        message="Недостаточно прав для оформления прихода давальческих"
      />
    );
  }

  if (clientQuery.isLoading) {
    return <Spin />;
  }

  const clientName = clientQuery.data?.name ?? `Клиент #${validId}`;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%", maxWidth: 720 }}>
      <Space>
        <Link to={`/clients/${validId}`}>← К карточке клиента</Link>
      </Space>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Приход давальческих · {clientName}
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Партии создаются с владельцем-клиентом и нулевой себестоимостью сервиса (BR-12). Учётная
        цена клиента хранится в позициях документа.
      </Typography.Paragraph>

      <Form<ReceiptFormValues>
        form={form}
        layout="vertical"
        initialValues={{
          items: [{ part: undefined, quantity: "1", client_unit_price: "0.00", condition: "new" }],
        }}
        onFinish={async (values) => {
          try {
            const items: ClientReceiptItemWrite[] = values.items.map((item) => ({
              part: item.part as number,
              quantity: item.quantity,
              client_unit_price: item.client_unit_price || "0.00",
              condition: item.condition || "new",
              note: item.note || "",
            }));
            const created = await createReceipt.mutateAsync({
              client: validId,
              warehouse: values.warehouse,
              document_number: values.document_number || "",
              date: values.date,
              comment: values.comment || "",
              items,
            });
            notification.success({ message: "Приход проведён" });
            navigate(`/clients/${validId}/receipts/${created.id}`);
          } catch (error) {
            if (!applyApiFieldErrors(form, error)) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось оформить приход"),
              });
            }
          }
        }}
      >
        <Form.Item
          name="warehouse"
          label="Склад клиента"
          rules={[{ required: true, message: "Укажите склад" }]}
        >
          <EntitySelect
            entity="warehouse"
            params={{ client: validId, kind: "client" }}
            placeholder="Склад клиента"
          />
        </Form.Item>
        <Form.Item name="document_number" label="Номер документа клиента">
          <Input />
        </Form.Item>
        <Form.Item name="date" label="Дата документа">
          <Input type="date" />
        </Form.Item>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>

        <Typography.Title level={5}>Позиции</Typography.Title>
        <Form.List
          name="items"
          rules={[
            {
              validator: async (_, items) => {
                if (!items || items.length < 1) {
                  return Promise.reject(new Error("Добавьте хотя бы одну позицию"));
                }
              },
            },
          ]}
        >
          {(fields, { add, remove }, { errors }) => (
            <Space direction="vertical" style={{ width: "100%" }} size="middle">
              {fields.map((field) => (
                <Space
                  key={field.key}
                  align="start"
                  style={{ width: "100%", display: "flex" }}
                  wrap
                >
                  <Form.Item
                    {...field}
                    name={[field.name, "part"]}
                    label="Номенклатура"
                    rules={[{ required: true, message: "Укажите номенклатуру" }]}
                    style={{ minWidth: 220, flex: 1 }}
                  >
                    <EntitySelect entity="part" />
                  </Form.Item>
                  <Form.Item
                    {...field}
                    name={[field.name, "quantity"]}
                    label="Кол-во"
                    rules={[{ required: true, message: "Укажите количество" }]}
                    style={{ width: 120 }}
                  >
                    <Input />
                  </Form.Item>
                  <Form.Item
                    {...field}
                    name={[field.name, "client_unit_price"]}
                    label="Цена клиента"
                    style={{ width: 140 }}
                  >
                    <Input placeholder="0.00" />
                  </Form.Item>
                  <Form.Item
                    {...field}
                    name={[field.name, "condition"]}
                    label="Состояние"
                    style={{ width: 160 }}
                  >
                    <Select options={LOT_CONDITION_OPTIONS} />
                  </Form.Item>
                  <Form.Item
                    {...field}
                    name={[field.name, "note"]}
                    label="Заметка"
                    style={{ width: 160 }}
                  >
                    <Input />
                  </Form.Item>
                  {fields.length > 1 ? (
                    <MinusCircleOutlined
                      style={{ marginTop: 36 }}
                      onClick={() => remove(field.name)}
                    />
                  ) : null}
                </Space>
              ))}
              <Form.ErrorList errors={errors} />
              <Button
                type="dashed"
                onClick={() => add({ quantity: "1", client_unit_price: "0.00", condition: "new" })}
                block
                icon={<PlusOutlined />}
              >
                Добавить позицию
              </Button>
            </Space>
          )}
        </Form.List>

        <Space style={{ marginTop: 24 }}>
          <Button type="primary" htmlType="submit" loading={createReceipt.isPending}>
            Провести приход
          </Button>
          <Button onClick={() => navigate(`/clients/${validId}`)}>Отмена</Button>
        </Space>
      </Form>
    </Space>
  );
}
