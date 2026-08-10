import { Button, Form, Input, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateTransfer } from "@/api/hooks/useLots";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { applyApiFieldErrors } from "@/shared/form";

type TransferFormValues = {
  part_id: number;
  from_warehouse: number;
  to_warehouse: number;
  quantity: string;
  owner?: number | null;
  comment?: string;
};

export function TransferPage() {
  const [form] = Form.useForm<TransferFormValues>();
  const navigate = useNavigate();
  const createTransfer = useCreateTransfer();
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);

  const partId = Form.useWatch("part_id", form) as number | undefined;
  const fromWarehouse = Form.useWatch("from_warehouse", form) as number | undefined;
  const quantity = Form.useWatch("quantity", form) as string | undefined;
  const owner = Form.useWatch("owner", form) as number | null | undefined;

  const onFinish = async (values: TransferFormValues) => {
    if (allocations.length === 0) {
      notification.error({ message: "Выберите партии для перемещения" });
      return;
    }
    try {
      for (const row of allocations) {
        await createTransfer.mutateAsync({
          lot: row.lot_id,
          from_warehouse: values.from_warehouse,
          to_warehouse: values.to_warehouse,
          quantity: row.quantity,
          owner: values.owner ?? null,
          comment: values.comment ?? "",
        });
      }
      notification.success({ message: "Перемещение выполнено" });
      navigate("/stock");
    } catch (error) {
      if (!applyApiFieldErrors(form, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось выполнить перемещение"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Перемещение
        </Typography.Title>
        <Link to="/stock">← К остаткам</Link>
      </Space>

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 640 }}
        onFinish={onFinish}
        initialValues={{ owner: null }}
      >
        <Form.Item
          name="part_id"
          label="Номенклатура"
          rules={[{ required: true, message: "Укажите номенклатуру" }]}
        >
          <EntitySelect entity="part" />
        </Form.Item>
        <Form.Item
          name="from_warehouse"
          label="Со склада"
          rules={[{ required: true, message: "Укажите склад-источник" }]}
        >
          <EntitySelect entity="warehouse" />
        </Form.Item>
        <Form.Item
          name="to_warehouse"
          label="На склад"
          rules={[{ required: true, message: "Укажите склад-приёмник" }]}
        >
          <EntitySelect entity="warehouse" />
        </Form.Item>
        <Form.Item name="owner" label="Владелец (пусто — сервис)">
          <EntitySelect entity="client" placeholder="Сервис" />
        </Form.Item>
        <Form.Item
          name="quantity"
          label="Количество"
          rules={[{ required: true, message: "Укажите количество" }]}
        >
          <Input placeholder="0" />
        </Form.Item>
        <Form.Item label="Партии">
          <LotPicker
            partId={partId ?? null}
            warehouseId={fromWarehouse ?? null}
            quantity={quantity ?? ""}
            ownerId={owner === undefined ? null : owner}
            onChange={setAllocations}
          />
        </Form.Item>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={createTransfer.isPending}>
          Переместить
        </Button>
      </Form>
    </Space>
  );
}
