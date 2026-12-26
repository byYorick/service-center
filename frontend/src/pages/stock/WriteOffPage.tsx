import { useStorageLocation } from "@/api/hooks/useStorageLocations";
import { decimalInput, quantityRules, matchesQuantity } from "./stockInput";
import { Button, Form, Input, Select, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateWriteOff } from "@/api/hooks/useLots";
import type { LotCondition } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { StorageLocationSelect } from "./StorageLocationSelect";
import { applyApiFieldErrors } from "@/shared/form";
import { LOT_CONDITION_OPTIONS } from "@/shared/labels";

type WriteOffFormValues = {
  part_id: number;
  warehouse: number;
  location?: number;
  quantity: string;
  reason: string;
  condition?: LotCondition;
  owner?: number | null;
};

export function WriteOffPage() {
  const [form] = Form.useForm<WriteOffFormValues>();
  const navigate = useNavigate();
  const createWriteOff = useCreateWriteOff();
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);

  const partId = Form.useWatch("part_id", form) as number | undefined;
  const warehouse = Form.useWatch("warehouse", form) as number | undefined;
  const location = Form.useWatch("location", form);
  const source = useStorageLocation(location);
  const quantity = Form.useWatch("quantity", form) as string | undefined;
  const condition = Form.useWatch("condition", form) as LotCondition | undefined;
  const owner = Form.useWatch("owner", form) as number | null | undefined;

  const onFinish = async (values: WriteOffFormValues) => {
    if (!matchesQuantity(allocations, values.quantity)) {
      notification.error({ message: "Сумма по партиям должна совпадать с количеством списания" });
      return;
    }
    try {
      await createWriteOff.mutateAsync({
        allocations: allocations.map((row) => ({ lot: row.lot_id, quantity: row.quantity })),
        warehouse: values.warehouse,
        location: values.location,
        reason: values.reason,
        owner: values.owner ?? null,
      });
      notification.success({ message: "Списание выполнено" });
      navigate("/stock");
    } catch (error) {
      if (!applyApiFieldErrors(form, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось выполнить списание"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Списание
        </Typography.Title>
        <Link to="/stock">← К остаткам</Link>
      </Space>

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 640 }}
        onFinish={onFinish}
        onValuesChange={(changed) => {
          if (
            Object.keys(changed).some((field) =>
              [
                "part_id",
                "warehouse",
                "from_warehouse",
                "location",
                "from_location",
                "owner",
                "condition",
              ].includes(field),
            )
          )
            setAllocations([]);
        }}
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
          name="warehouse"
          label="Склад"
          rules={[{ required: true, message: "Укажите склад" }]}
        >
          <EntitySelect
            entity="warehouse"
            onChange={() => form.setFieldValue("location", undefined)}
          />
        </Form.Item>
        {warehouse && (
          <Form.Item
            name="location"
            label="Адрес списания"
            extra="Для списания из карантина выберите его явно. Без адреса доступны только свободные детали."
          >
            <StorageLocationSelect warehouse={warehouse} placeholder="Выбрать по остатку партии" />
          </Form.Item>
        )}
        <Form.Item name="owner" label="Владелец (пусто — сервис)">
          <EntitySelect entity="client" placeholder="Сервис" />
        </Form.Item>
        <Form.Item name="condition" label="Состояние">
          <Select allowClear options={LOT_CONDITION_OPTIONS} placeholder="Любое" />
        </Form.Item>
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={decimalInput}
          rules={quantityRules}
        >
          <Input inputMode="decimal" placeholder="0" />
        </Form.Item>
        <Form.Item
          name="reason"
          label="Причина"
          rules={[{ required: true, whitespace: true, message: "Укажите причину списания" }]}
        >
          <Input.TextArea maxLength={1000} rows={2} />
        </Form.Item>
        <Typography.Paragraph type="secondary">
          Списание уменьшит остаток сразу. Для брака укажите дефект в причине. Если партия лежит в
          нескольких ячейках, выберите конкретный адрес.
        </Typography.Paragraph>
        <Form.Item label="Партии">
          <LotPicker
            key={JSON.stringify([partId, owner, warehouse, location, condition])}
            partId={partId ?? null}
            warehouseId={warehouse ?? null}
            locationId={location}
            availableOnly={source.data?.kind !== "quarantine"}
            quantity={quantity ?? ""}
            condition={condition}
            ownerId={owner === undefined ? null : owner}
            onChange={setAllocations}
          />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={createWriteOff.isPending} danger>
          Списать
        </Button>
      </Form>
    </Space>
  );
}
