import { Alert, Button, Col, Form, Input, InputNumber, Modal, Row, Select } from "antd";
import dayjs from "dayjs";
import type { OfferFeedCandidate } from "@/api/hooks/useIntegrationPreview";
import { type SupplierOffer, useSaveOffer } from "@/api/hooks/useProcurement";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";
import { getApiErrorDetail, getApiFieldErrors } from "@/api/errors";
import { moneyRule, normalize, quantityRule } from "./supply";
const CURRENCIES = ["RUB", "USD", "EUR", "CNY"];
export function OfferForm({
  offer,
  draft,
  onClose,
}: {
  offer?: SupplierOffer;
  draft?: OfferFeedCandidate;
  onClose: () => void;
}) {
  const [form] = Form.useForm<SupplierOffer>();
  const save = useSaveOffer();
  const source = offer ?? draft;
  const currency = Form.useWatch("currency", form);
  return (
    <Modal
      title={offer ? "Предложение поставщика" : "Новое предложение"}
      width={720}
      open
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={
          source
            ? {
                ...source,
                observed_at: source.observed_at ?? dayjs().format("YYYY-MM-DDTHH:mm:ss"),
              }
            : {
                observed_at: dayjs().format("YYYY-MM-DDTHH:mm:ss"),
                source: "Вручную",
                currency: "RUB",
                pack_size: "1",
                minimum_quantity: "1",
                order_multiple: "1",
              }
        }
        onFinish={async (data) => {
          try {
            await save.mutateAsync({
              id: offer?.id,
              data: {
                ...data,
                observed_at: data.observed_at ? dayjs(data.observed_at).toISOString() : undefined,
                delivery_cost: data.delivery_cost || null,
                available_quantity: data.available_quantity || null,
                lead_days: data.lead_days ?? null,
              },
            });
            onClose();
          } catch (error) {
            const fields = getApiFieldErrors(error);
            form.setFields(
              Object.entries(fields).map(([name, errors]) => ({
                name: name as keyof SupplierOffer,
                errors,
              })),
            );
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить предложение"),
            });
          }
        }}
      >
        <Alert
          type="info"
          message={
            "Цена за единицу и доставка за весь заказ в " +
            (currency ?? "RUB") +
            ". Пустое наличие означает неизвестный остаток, 0 — товара нет."
          }
        />
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <Form.Item name="supplier" label="Поставщик" rules={[{ required: true }]}>
              <EntitySelect
                entity="supplier"
                extraOptions={
                  source ? [{ value: source.supplier, label: source.supplier_name }] : []
                }
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="part" label="Номенклатура" rules={[{ required: true }]}>
              <EntitySelect
                entity="part"
                extraOptions={
                  source
                    ? [
                        {
                          value: source.part,
                          label: source.part_article + " · " + source.part_name,
                        },
                      ]
                    : []
                }
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="vendor_sku" label="Артикул поставщика" rules={[{ required: true }]}>
              <Input maxLength={128} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="url" label="Страница товара">
              <Input type="url" maxLength={500} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="unit_price"
              label="Цена за единицу"
              normalize={normalize}
              rules={[{ required: true }, moneyRule]}
            >
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="currency" label="Валюта" rules={[{ required: true }]}>
              <Select options={CURRENCIES.map((value) => ({ value }))} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="delivery_cost"
              normalize={normalize}
              rules={[moneyRule]}
              label="Доставка"
            >
              <Input inputMode="decimal" placeholder="Неизвестно" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="pack_size"
              normalize={normalize}
              rules={[{ required: true }, quantityRule]}
              label="Упаковка"
            >
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="minimum_quantity"
              normalize={normalize}
              rules={[{ required: true }, quantityRule]}
              label="Мин. заказ"
            >
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="order_multiple"
              normalize={normalize}
              rules={[{ required: true }, quantityRule]}
              label="Кратность"
            >
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item
              name="available_quantity"
              normalize={normalize}
              rules={[{ pattern: /^\d{1,9}(?:\.\d{1,3})?$/, message: "Укажите остаток от нуля" }]}
              label="Наличие"
            >
              <Input inputMode="decimal" placeholder="Неизвестно" />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="lead_days" label="Срок, дней">
              <InputNumber min={0} max={32767} precision={0} />
            </Form.Item>
          </Col>
          <Col xs={12} sm={8}>
            <Form.Item name="valid_until" label="Действует по" rules={[{ required: true }]}>
              <Input type="date" />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item
              name="observed_at"
              label="Проверено"
              rules={[{ required: true }]}
              getValueProps={(v?: string) => ({
                value: v ? dayjs(v).format("YYYY-MM-DDTHH:mm:ss") : "",
              })}
            >
              <Input type="datetime-local" step={1} />
            </Form.Item>
            <Button
              type="link"
              onClick={() =>
                form.setFieldValue("observed_at", dayjs().format("YYYY-MM-DDTHH:mm:ss"))
              }
            >
              Проверено сейчас
            </Button>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="source" label="Источник данных" rules={[{ required: true }]}>
              <Input maxLength={255} />
            </Form.Item>
          </Col>
        </Row>
      </Form>
    </Modal>
  );
}
