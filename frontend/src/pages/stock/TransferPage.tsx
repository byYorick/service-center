import { useStorageLocation } from "@/api/hooks/useStorageLocations";
import { decimalInput, quantityRules, matchesQuantity } from "./stockInput";
import { Button, Form, Input, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateTransfer } from "@/api/hooks/useLots";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { StorageLocationSelect } from "./StorageLocationSelect";
import { applyApiFieldErrors } from "@/shared/form";

type TransferFormValues = {
  part_id: number;
  from_warehouse: number;
  to_warehouse: number;
  from_location?: number;
  to_location?: number;
  quantity: string;
  owner?: number | null;
  comment?: string;
};

export function TransferPage() {
  const [form] = Form.useForm<TransferFormValues>();
  const destination = Form.useWatch("to_location", form);
  const quarantine = useStorageLocation(destination).data?.kind === "quarantine";
  const navigate = useNavigate();
  const createTransfer = useCreateTransfer();
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);

  const partId = Form.useWatch("part_id", form) as number | undefined;
  const fromWarehouse = Form.useWatch("from_warehouse", form) as number | undefined;
  const toWarehouse = Form.useWatch("to_warehouse", form);
  const fromLocation = Form.useWatch("from_location", form);
  const quantity = Form.useWatch("quantity", form) as string | undefined;
  const owner = Form.useWatch("owner", form) as number | null | undefined;

  const onFinish = async (values: TransferFormValues) => {
    if (!matchesQuantity(allocations, values.quantity)) {
      notification.error({
        message: "Сумма по партиям должна совпадать с количеством перемещения",
      });
      return;
    }
    try {
      await createTransfer.mutateAsync({
        allocations: allocations.map((row) => ({ lot: row.lot_id, quantity: row.quantity })),
        from_warehouse: values.from_warehouse,
        to_warehouse: values.to_warehouse,
        from_location: values.from_location,
        to_location: values.to_location,
        owner: values.owner ?? null,
        comment: values.comment ?? "",
      });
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
          name="from_warehouse"
          label="Со склада"
          rules={[{ required: true, message: "Укажите склад-источник" }]}
        >
          <EntitySelect
            entity="warehouse"
            onChange={() => form.setFieldValue("from_location", undefined)}
          />
        </Form.Item>
        <Form.Item
          name="to_warehouse"
          label="На склад"
          rules={[{ required: true, message: "Укажите склад-приёмник" }]}
        >
          <EntitySelect
            entity="warehouse"
            onChange={() => form.setFieldValue("to_location", undefined)}
          />
        </Form.Item>
        {fromWarehouse && (
          <Form.Item
            name="from_location"
            label="С адреса"
            rules={[
              {
                required: fromWarehouse === toWarehouse,
                message: "Выберите адрес отправления внутри склада",
              },
            ]}
          >
            <StorageLocationSelect
              warehouse={fromWarehouse}
              exclude={destination}
              allowedKinds={["cell", "unplaced"]}
              placeholder="Допущенные остатки склада"
            />
          </Form.Item>
        )}
        {toWarehouse && (
          <Form.Item
            name="to_location"
            label="На адрес"
            rules={[
              {
                required: fromWarehouse === toWarehouse,
                message: "Выберите другой адрес назначения",
              },
            ]}
          >
            <StorageLocationSelect warehouse={toWarehouse} exclude={fromLocation} />
          </Form.Item>
        )}
        <Form.Item name="owner" label="Владелец (пусто — сервис)">
          <EntitySelect entity="client" placeholder="Сервис" />
        </Form.Item>
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={decimalInput}
          rules={quantityRules}
        >
          <Input inputMode="decimal" placeholder="0" />
        </Form.Item>
        <Form.Item label="Партии">
          <LotPicker
            key={JSON.stringify([partId, owner, fromWarehouse, fromLocation])}
            partId={partId ?? null}
            warehouseId={fromWarehouse ?? null}
            locationId={fromLocation}
            availableOnly
            quantity={quantity ?? ""}
            ownerId={owner === undefined ? null : owner}
            onChange={setAllocations}
          />
        </Form.Item>
        <Form.Item
          name="comment"
          label={quarantine ? "Причина карантина" : "Комментарий"}
          rules={[{ required: quarantine, whitespace: true, message: "Укажите причину карантина" }]}
        >
          <Input.TextArea rows={2} />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={createTransfer.isPending}>
          Переместить
        </Button>
      </Form>
    </Space>
  );
}
