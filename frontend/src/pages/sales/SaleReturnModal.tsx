import { Table } from "@/components/AdaptiveTable";
import { Button, Form, Input, Modal, Select, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useState } from "react";
import Decimal from "decimal.js";
import type { PaymentMethod, Sale } from "@/api/types";
import { PAYMENT_METHOD_OPTIONS } from "@/shared/labels";
import { formatQuantity } from "@/shared/quantity";
import { normalizeDecimal, isPositiveQuantity, remainingReturnQty } from "./saleQuantity";
type ReturnQtyMap = Record<number, string>;

export function SaleReturnModal({
  open,
  sale,
  loading,
  onCancel,
  onSubmit,
}: {
  open: boolean;
  sale: Sale;
  loading: boolean;
  onCancel: () => void;
  onSubmit: (payload: {
    items: { sale_item: number; quantity: string }[];
    method: PaymentMethod;
    comment?: string;
  }) => Promise<void>;
}) {
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [comment, setComment] = useState("");
  const [qtyMap, setQtyMap] = useState<ReturnQtyMap>({});

  const rows = sale.items
    .map((item) => {
      const remaining = remainingReturnQty(item, sale.returns);
      return { item, remaining };
    })
    .filter((row) => isPositiveQuantity(row.remaining));

  return (
    <Modal
      title="Возврат от покупателя"
      open={open}
      onCancel={onCancel}
      onOk={() => {
        const items = [];
        for (const [id, raw] of Object.entries(qtyMap)) {
          const quantity = normalizeDecimal(raw);
          if (!quantity || /^0+([.]0{1,3})?$/.test(quantity)) continue;
          const row = rows.find((row) => String(row.item.id) === id);
          if (!row || !isPositiveQuantity(quantity) || new Decimal(quantity).gt(row.remaining)) {
            notification.error({
              message:
                "Проверьте количество по каждой партии. Укажите не больше доступного, до трёх знаков после запятой.",
            });
            return;
          }
          items.push({ sale_item: row.item.id, quantity });
        }
        if (items.length === 0) {
          notification.error({ message: "Укажите количество хотя бы по одной позиции" });
          return;
        }
        void onSubmit({
          items,
          method,
          comment: comment.trim() || undefined,
        });
      }}
      confirmLoading={loading}
      okText="Оформить возврат"
      destroyOnHidden
      width={720}
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Укажите количество для возврата. Пустые строки останутся в продаже. Деньги вернутся из
          кассы, запчасти поступят на склад.
        </Typography.Paragraph>
        <Button
          disabled={loading}
          onClick={() =>
            setQtyMap(Object.fromEntries(rows.map((row) => [row.item.id, row.remaining])))
          }
        >
          Вернуть всё
        </Button>
        <Table
          size="small"
          rowKey={(row) => row.item.id}
          pagination={false}
          dataSource={rows}
          locale={{ emptyText: "Нечего возвращать" }}
          columns={[
            {
              title: "Позиция",
              key: "name",
              render: (_, row) =>
                `${row.item.part_article} · ${row.item.part_name} · ${row.item.lot_barcode}`,
            },
            {
              title: "Доступно",
              key: "remaining",
              width: 100,
              render: (_, row) => formatQuantity(row.remaining),
            },
            {
              title: "Вернуть",
              key: "qty",
              width: 120,
              render: (_, row) => (
                <Input
                  aria-label={`Вернуть из партии ${row.item.lot_barcode}, позиция ${row.item.id}`}
                  placeholder="0"
                  inputMode="decimal"
                  disabled={loading}
                  value={qtyMap[row.item.id] ?? ""}
                  onChange={(e) =>
                    setQtyMap((prev) => ({ ...prev, [row.item.id]: e.target.value }))
                  }
                />
              ),
            },
          ]}
        />
        <Form.Item label="Способ возврата" style={{ marginBottom: 0 }}>
          <Select value={method} options={PAYMENT_METHOD_OPTIONS} onChange={setMethod} />
        </Form.Item>
        <Input.TextArea
          rows={2}
          placeholder="Комментарий (необязательно)"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Space>
    </Modal>
  );
}
