import { Form, Input, Modal, Select, Space, Table, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useEffect, useState } from "react";
import type { PaymentMethod, Sale } from "@/api/types";
import { PAYMENT_METHOD_OPTIONS } from "@/shared/labels";
import { formatQuantity } from "@/shared/quantity";
import { isPositiveQuantity, remainingReturnQty } from "./saleQuantity";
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

  useEffect(() => {
    if (!open) {
      return;
    }
    const next: ReturnQtyMap = {};
    for (const item of sale.items) {
      const remaining = remainingReturnQty(item, sale.returns);
      if (isPositiveQuantity(remaining)) {
        next[item.id] = remaining;
      }
    }
    setQtyMap(next);
    setMethod("cash");
    setComment("");
  }, [open, sale]);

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
        const items = Object.entries(qtyMap)
          .filter(([, qty]) => isPositiveQuantity(qty))
          .map(([saleItemId, quantity]) => ({
            sale_item: Number(saleItemId),
            quantity,
          }));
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
          Деньги вернутся из кассы, партии — с исходной себестоимостью (BR-36).
        </Typography.Paragraph>
        <Table
          scroll={{ x: "max-content" }}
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
