import { Alert, Card, Flex, Button, Col, Form, Input, Modal, Row, Select } from "antd";
import Decimal from "decimal.js";
import dayjs from "dayjs";
import { type RequestSeed, normalize, quantityRule } from "./supply";
import { formatQuantity } from "@/shared/quantity";
import { getApiErrorDetail } from "@/api/errors";
import {
  type RequestWrite,
  useProcurementList,
  useProcurementNeeds,
  useOfferComparison,
  usePurchaseRequestMutation,
} from "@/api/hooks/useProcurement";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";

function RequestLine({
  index,
  supplier,
  seed,
  remove,
}: {
  index: number;
  supplier?: number;
  seed?: RequestSeed;
  remove?: () => void;
}) {
  const form = Form.useFormInstance<RequestWrite>();
  const line = Form.useWatch((values: RequestWrite) => values.items?.[index], form);
  const part = line?.part;
  const needs = useProcurementNeeds(part);
  const offers = useProcurementList(
    "/supplier-offers/",
    { part, supplier, page_size: 100 },
    Boolean(part && supplier),
  );
  const selected = offers.data?.results.find((row) => row.id === line?.offer);
  const wanted =
    line?.quantity && quantityRule.pattern.test(line.quantity) ? line.quantity : undefined;
  const quotes = useOfferComparison(selected?.part, wanted);
  const quote = quotes.data?.find((row) => row.offer.id === selected?.id);
  const need = needs.data?.find((row) => row.id === line?.requirement);
  return (
    <Card
      size="small"
      title={"Позиция " + (index + 1)}
      extra={
        remove && (
          <Button type="link" danger onClick={remove}>
            Убрать
          </Button>
        )
      }
    >
      <Row gutter={[12, 0]}>
        <Col xs={24} md={10}>
          <Form.Item name={[index, "part"]} label="Номенклатура" rules={[{ required: true }]}>
            <EntitySelect
              disabled={!!seed?.items[index]?.expected_shortage}
              entity="part"
              extraOptions={seed?.parts}
              onChange={() => {
                form.setFieldValue(["items", index, "requirement"], undefined);
                form.setFieldValue(["items", index, "offer"], undefined);
              }}
            />
          </Form.Item>
        </Col>
        <Col xs={12} md={4}>
          <Form.Item
            name={[index, "quantity"]}
            label="Количество"
            normalize={normalize}
            rules={[{ required: true }, quantityRule]}
          >
            <Input inputMode="decimal" />
          </Form.Item>
        </Col>
        <Col xs={12} md={10}>
          <Form.Item name={[index, "requirement"]} label="Потребность заказа">
            <Select
              allowClear
              disabled={!part || !!seed?.items[index]?.expected_shortage}
              loading={needs.isFetching}
              placeholder="На склад"
              options={needs.data?.map((row) => ({
                value: row.id,
                label: `${row.order_number} · ${formatQuantity(row.remaining)} к обеспечению`,
              }))}
            />
          </Form.Item>
        </Col>
        <Col xs={24} md={24}>
          <Form.Item name={[index, "offer"]} label="Предложение поставщика">
            <Select
              allowClear
              disabled={!part || !supplier}
              loading={offers.isFetching}
              placeholder="Без предложения"
              options={offers.data?.results.map((offer) => ({
                value: offer.id,
                disabled: dayjs(offer.valid_until).isBefore(dayjs(), "day"),
                label: `${offer.vendor_sku} · ${offer.unit_price} ${offer.currency ?? "RUB"} · до ${offer.valid_until}`,
              }))}
            />
          </Form.Item>
        </Col>
      </Row>
      {(offers.error || needs.error || quotes.error) && (
        <Alert
          type="error"
          message={getApiErrorDetail(offers.error || needs.error || quotes.error)}
        />
      )}
      {line?.requirement && needs.isSuccess && !need && (
        <Alert
          type="warning"
          message="Потребность уже покрыта или закрыта. Выберите другую или снимите привязку."
        />
      )}
      {quote && (
        <Alert
          type={!quote.fresh || quote.availability !== "enough" ? "warning" : "info"}
          message={`С учётом упаковки к заказу ${formatQuantity(quote.quantity)} · товар ${quote.goods_total} ${selected?.currency}`}
          description={
            !quote.fresh
              ? "Предложение устарело"
              : quote.availability === "shortfall"
                ? "У поставщика недостаточно товара. Уточните срок поставки."
                : quote.availability === "unknown"
                  ? "Наличие неизвестно"
                  : "Количество доступно у поставщика"
          }
        />
      )}
      {need && (
        <div>
          При поступлении резерв по заказу {need.order_number} составит до{" "}
          {Decimal.min(need.remaining, quote?.quantity ?? wanted ?? "0").toFixed()}. Остальное
          поступит в свободный запас.
        </div>
      )}
    </Card>
  );
}

export function RequestForm({
  seed,
  onClose,
  onCreated,
}: {
  seed?: RequestSeed;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [form] = Form.useForm<RequestWrite>();
  const draft = seed?.draft;
  const supplier = Form.useWatch("supplier", form);
  const request = usePurchaseRequestMutation();
  return (
    <Modal
      open
      width={760}
      title={draft ? "Изменить заявку №" + draft.id : "Новая заявка на закупку"}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={draft ? "Сохранить изменения" : "Создать заявку"}
      cancelText="Отмена"
      confirmLoading={request.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          comment: draft?.comment ?? "",
          supplier: seed?.supplier?.value,
          expected_on: seed?.expected,
          items: seed?.items.map((row) => ({ ...row, quantity: formatQuantity(row.quantity) })) ?? [
            { quantity: "1" },
          ],
        }}
        onFinish={async (payload) => {
          try {
            const repair = seed?.items[0]?.expected_shortage;
            if (repair)
              payload = { ...payload, items: [{ ...payload.items[0], expected_shortage: repair }] };
            await request.mutateAsync(
              draft
                ? {
                    action: "revise",
                    id: draft.id,
                    payload: { ...payload, revision: draft.updated_at },
                  }
                : { action: "create", payload },
            );
            notification.success({
              message: draft ? "Черновик обновлён" : "Черновик заявки создан",
            });
            onCreated();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось создать заявку") });
          }
        }}
      >
        <Row gutter={12}>
          <Col xs={24} sm={14}>
            <Form.Item name="supplier" label="Поставщик" rules={[{ required: true }]}>
              <EntitySelect
                entity="supplier"
                extraOptions={seed?.supplier ? [seed.supplier] : []}
                onChange={() => {
                  const lines = form.getFieldValue("items") as RequestWrite["items"] | undefined;
                  form.setFieldValue(
                    "items",
                    lines?.map((item) => ({ ...item, offer: undefined })),
                  );
                }}
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={10}>
            <Form.Item
              name="expected_on"
              label="Ожидаемая дата"
              rules={[
                { required: true },
                {
                  validator: (_, v: string) =>
                    v && dayjs(v).isBefore(dayjs(), "day")
                      ? Promise.reject(new Error("Выберите сегодня или более позднюю дату"))
                      : Promise.resolve(),
                },
              ]}
            >
              <Input type="date" min={dayjs().format("YYYY-MM-DD")} />
            </Form.Item>
          </Col>
        </Row>
        <Form.List name="items">
          {(rows, { add, remove }) => (
            <Flex vertical gap="small">
              {rows.map((row) => (
                <RequestLine
                  key={row.key}
                  index={row.name}
                  supplier={supplier}
                  seed={seed}
                  remove={rows.length > 1 ? () => remove(row.name) : undefined}
                />
              ))}
              <Button
                disabled={rows.length >= 100 || !!seed?.items[0]?.expected_shortage}
                onClick={() => add({ quantity: "1" })}
              >
                Добавить позицию
              </Button>
            </Flex>
          )}
        </Form.List>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
