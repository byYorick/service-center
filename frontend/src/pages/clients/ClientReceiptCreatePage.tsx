import { useRef } from "react";
import { useBeforeUnload, useBlocker } from "react-router-dom";
import { Grid, Modal } from "antd";
import { decimalInput, quantityRules } from "../stock/stockInput";
import { routeId } from "@/shared/routeId";
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Form, Input, Select, Space, Spin, Typography } from "antd";
import { notification } from "@/shared/feedback";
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

const TABLE_COLUMNS = "minmax(200px, 2fr) 100px 120px 140px minmax(120px, 1fr) 40px";

export function ClientReceiptCreatePage() {
  const { id } = useParams();
  const validId = routeId(id);
  const navigate = useNavigate();
  const { role } = useAuth();
  const clientQuery = useClient(validId);
  const createReceipt = useCreateClientReceipt();
  const [form] = Form.useForm<ReceiptFormValues>();

  const posted = useRef(false);
  const narrow = !Grid.useBreakpoint().lg;
  const dirty = () => !posted.current && form.isFieldsTouched();
  const blocker = useBlocker(({ nextLocation }) => nextLocation.pathname !== "/login" && dirty());
  useBeforeUnload((event) => {
    if (dirty()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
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
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <div>
          <Typography.Title level={3} style={{ margin: 0 }}>
            Приход давальческих · {clientName}
          </Typography.Title>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            Несколько позиций одним проведением. Партии с владельцем-клиентом и нулевой
            себестоимостью сервиса (BR-12).
          </Typography.Paragraph>
        </div>
        <Link to={`/clients/${validId}?tab=stock`}>К складу клиента</Link>
      </Space>

      <Modal
        open={blocker.state === "blocked"}
        title="Выйти без проведения прихода?"
        onCancel={() => blocker.reset?.()}
        onOk={() => blocker.proceed?.()}
        okText="Уйти без сохранения"
        cancelText="Остаться"
      >
        Введённые строки будут потеряны.
      </Modal>
      <Card>
        <Form<ReceiptFormValues>
          form={form}
          disabled={createReceipt.isPending}
          layout="vertical"
          initialValues={{
            items: [
              { part: undefined, quantity: "1", client_unit_price: "0.00", condition: "new" },
            ],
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
                date: values.date || undefined,
                comment: values.comment || "",
                items,
              });
              posted.current = true;
              notification.success({ message: "Приход проведён" });
              void navigate(`/clients/${validId}/receipts/${created.id}`);
            } catch (error) {
              if (!applyApiFieldErrors(form, error)) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось оформить приход"),
                });
              }
            }
          }}
        >
          <Space wrap size="middle" style={{ width: "100%", marginBottom: 8 }}>
            <Form.Item
              name="warehouse"
              label="Склад клиента"
              rules={[{ required: true, message: "Укажите склад" }]}
              style={{ marginBottom: 0, minWidth: 260 }}
            >
              <EntitySelect
                entity="warehouse"
                params={{ client: validId, kind: "client" }}
                placeholder="Склад клиента"
              />
            </Form.Item>
            <Form.Item
              name="document_number"
              label="№ документа клиента"
              style={{ marginBottom: 0 }}
            >
              <Input placeholder="Необязательно" style={{ width: 180 }} />
            </Form.Item>
            <Form.Item name="date" label="Дата" style={{ marginBottom: 0 }}>
              <Input type="date" style={{ width: 160 }} />
            </Form.Item>
            <Form.Item name="comment" label="Комментарий" style={{ marginBottom: 0, flex: 1 }}>
              <Input placeholder="Необязательно" style={{ minWidth: 180 }} />
            </Form.Item>
          </Space>

          <Typography.Text strong style={{ display: "block", marginBottom: 8 }}>
            Позиции
          </Typography.Text>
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
              <Space direction="vertical" style={{ width: "100%" }} size="small">
                <div
                  style={{
                    display: narrow ? "none" : "grid",
                    gridTemplateColumns: TABLE_COLUMNS,
                    gap: 8,
                    padding: "4px 0",
                    color: "rgba(0,0,0,0.45)",
                    fontSize: 12,
                  }}
                >
                  <span>Номенклатура</span>
                  <span>Кол-во</span>
                  <span>Цена клиента</span>
                  <span>Состояние</span>
                  <span>Заметка</span>
                  <span />
                </div>
                {fields.map((field) => (
                  <div
                    key={field.key}
                    style={{
                      display: "grid",
                      gridTemplateColumns: narrow ? "minmax(0,1fr)" : TABLE_COLUMNS,
                      borderBottom: narrow ? "1px solid #ddd" : undefined,
                      paddingBottom: narrow ? 12 : 0,
                      gap: 8,
                      alignItems: "start",
                    }}
                  >
                    <Form.Item
                      {...field}
                      name={[field.name, "part"]}
                      label={narrow ? "Номенклатура" : undefined}
                      rules={[{ required: true, message: "Укажите" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <EntitySelect entity="part" placeholder="Номенклатура" />
                    </Form.Item>
                    <Form.Item
                      {...field}
                      name={[field.name, "quantity"]}
                      label={narrow ? "Количество" : undefined}
                      normalize={decimalInput}
                      rules={quantityRules}
                      style={{ marginBottom: 0 }}
                    >
                      <Input />
                    </Form.Item>
                    <Form.Item
                      {...field}
                      name={[field.name, "client_unit_price"]}
                      label={narrow ? "Цена клиента" : undefined}
                      normalize={decimalInput}
                      rules={[{ pattern: /^\d{1,10}(?:\.\d{1,2})?$/, message: "Цена до копеек" }]}
                      style={{ marginBottom: 0 }}
                    >
                      <Input inputMode="decimal" placeholder="0.00" />
                    </Form.Item>
                    <Form.Item
                      {...field}
                      name={[field.name, "condition"]}
                      label={narrow ? "Состояние" : undefined}
                      style={{ marginBottom: 0 }}
                    >
                      <Select options={LOT_CONDITION_OPTIONS} />
                    </Form.Item>
                    <Form.Item
                      {...field}
                      name={[field.name, "note"]}
                      label={narrow ? "Заметка" : undefined}
                      style={{ marginBottom: 0 }}
                    >
                      <Input placeholder="—" />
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
                <Form.ErrorList errors={errors} />
                <Button
                  type="dashed"
                  onClick={() =>
                    add({ quantity: "1", client_unit_price: "0.00", condition: "new" })
                  }
                  block
                  icon={<PlusOutlined />}
                >
                  Добавить строку
                </Button>
              </Space>
            )}
          </Form.List>

          <Space style={{ marginTop: 24 }}>
            <Button type="primary" htmlType="submit" loading={createReceipt.isPending}>
              Провести приход
            </Button>
            <Button onClick={() => void navigate(`/clients/${validId}?tab=stock`)}>Отмена</Button>
          </Space>
        </Form>
      </Card>
    </Space>
  );
}
