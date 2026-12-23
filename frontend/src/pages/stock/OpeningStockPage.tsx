import { useStorageLocation } from "@/api/hooks/useStorageLocations";
import { decimalInput, quantityRules } from "./stockInput";
import { Alert, Button, Form, Input, Select, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateOpeningStock } from "@/api/hooks/useLots";
import type { LotCondition } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { StorageLocationSelect } from "./StorageLocationSelect";
import { applyApiFieldErrors } from "@/shared/form";
import { LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { PERM_VIEW_COST } from "@/shared/permissions";

type OpeningFormValues = {
  part: number;
  warehouse: number;
  location?: number;
  quantity: string;
  unit_cost?: string;
  condition?: LotCondition;
  sale_price?: string;
  note?: string;
  comment?: string;
};

/**
 * Ввод уже имеющихся запчастей на склад сервиса.
 * Не создаёт закупку и не трогает кассу — только партия + движение opening_in.
 */
export function OpeningStockPage() {
  const [form] = Form.useForm<OpeningFormValues>();
  const warehouse = Form.useWatch("warehouse", form);
  const destination = Form.useWatch("location", form);
  const quarantine = useStorageLocation(destination).data?.kind === "quarantine";
  const navigate = useNavigate();
  const createOpening = useCreateOpeningStock();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);

  const onFinish = async (values: OpeningFormValues) => {
    try {
      const result = await createOpening.mutateAsync({
        part: values.part,
        warehouse: values.warehouse,
        location: values.location,
        quantity: values.quantity,
        unit_cost: canViewCost ? values.unit_cost || "0.00" : "0.00",
        condition: values.condition,
        sale_price: values.sale_price?.trim() ? values.sale_price : null,
        note: values.note?.trim() || "",
        comment: values.comment?.trim() || "",
      });
      notification.success({
        message: "Остаток оприходован",
        description: `Партия ${result.lot_barcode}`,
      });
      navigate(`/stock/lots/${result.lot_id}`);
    } catch (error) {
      if (!applyApiFieldErrors(form, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось оприходовать остаток"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Ввод остатков
        </Typography.Title>
        <Link to="/stock">← К остаткам</Link>
      </Space>

      <Alert
        type="info"
        showIcon
        message="Для уже купленных запчастей"
        description="Создаётся партия на складе сервиса без документа закупки и без расхода по кассе. В отчётах закупок не появится."
      />

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 640 }}
        onFinish={onFinish}
        initialValues={{ condition: "new", unit_cost: "0.00" }}
      >
        <Form.Item
          name="part"
          label="Номенклатура"
          rules={[{ required: true, message: "Укажите номенклатуру" }]}
        >
          <EntitySelect entity="part" placeholder="Артикул или название" />
        </Form.Item>

        <Form.Item
          name="warehouse"
          label="Склад"
          rules={[{ required: true, message: "Укажите склад сервиса" }]}
        >
          <EntitySelect
            entity="warehouse"
            onChange={() => form.setFieldValue("location", undefined)}
            placeholder="Основной склад"
            params={{ kind: "service_main" }}
          />
        </Form.Item>

        {warehouse && (
          <Form.Item name="location" label="Адрес размещения">
            <StorageLocationSelect warehouse={warehouse} />
          </Form.Item>
        )}
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={decimalInput}
          rules={quantityRules}
        >
          <Input inputMode="decimal" placeholder="0" />
        </Form.Item>

        <Form.Item name="condition" label="Состояние">
          <Select options={LOT_CONDITION_OPTIONS} />
        </Form.Item>

        {canViewCost ? (
          <Form.Item
            name="unit_cost"
            normalize={decimalInput}
            label="Себестоимость единицы"
            extra="Для оценки склада и маржи. Если неизвестна — оставьте 0."
          >
            <Input inputMode="decimal" placeholder="0.00" />
          </Form.Item>
        ) : null}

        <Form.Item name="sale_price" normalize={decimalInput} label="Цена продажи (необязательно)">
          <Input inputMode="decimal" placeholder="Из номенклатуры, если пусто" />
        </Form.Item>

        <Form.Item name="note" label="Примечание к партии">
          <Input.TextArea rows={2} placeholder="Состояние, место хранения…" />
        </Form.Item>

        <Form.Item
          name="comment"
          label={quarantine ? "Причина карантина" : "Комментарий к движению"}
          rules={[{ required: quarantine, whitespace: true, message: "Укажите причину карантина" }]}
        >
          <Input.TextArea rows={2} placeholder="Например: остатки на 10.08.2026" />
        </Form.Item>

        <Button type="primary" htmlType="submit" loading={createOpening.isPending}>
          Оприходовать
        </Button>
      </Form>
    </Space>
  );
}
