import { Form, Input, Modal, Select, Switch } from "antd";
import { useCreatePart } from "@/api/hooks/useParts";
import { usePartCategories } from "@/api/hooks/usePartCategories";
import type { Part, PartWrite } from "@/api/types";
import { getApiErrorDetail } from "@/api/errors";
import { notification } from "@/shared/feedback";
import { applyApiFieldErrors } from "@/shared/form";

export function PartFormFields({
  categoryOptions,
}: {
  categoryOptions: { value: number; label: string }[];
}) {
  return (
    <>
      <Form.Item name="article" label="Артикул" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="category_id" label="Категория">
        <Select allowClear options={categoryOptions} placeholder="Без категории" />
      </Form.Item>
      <Form.Item name="unit" label="Ед. изм.">
        <Input />
      </Form.Item>
      <Form.Item
        name="sale_price"
        normalize={(value: string) => value.replace(",", ".")}
        label="Цена продажи"
      >
        <Input placeholder="0.00" />
      </Form.Item>
      <Form.Item
        name="min_stock"
        normalize={(value: string) => value.replace(",", ".")}
        label="Мин. остаток"
      >
        <Input placeholder="0" />
      </Form.Item>
      <Form.Item name="is_active" label="Активна" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}

export function CreatePartDialog({
  categoryId = null,
  onClose,
  onCreated,
}: {
  categoryId?: number | null;
  onClose: () => void;
  onCreated?: (part: Part) => void;
}) {
  const [partCreateForm] = Form.useForm<PartWrite>();
  const createPart = useCreatePart();
  const categories = usePartCategories({ page_size: 200 });
  const categoryOptions = (categories.data?.results ?? [])
    .filter((c) => c.is_active)
    .map((c) => ({ value: c.id, label: c.name }));
  return (
    <Modal
      title="Новая позиция"
      open
      onCancel={() => onClose()}
      onOk={() => partCreateForm.submit()}
      confirmLoading={createPart.isPending}
      destroyOnHidden
      okText="Создать"
      cancelText="Отмена"
    >
      <Form
        form={partCreateForm}
        initialValues={{
          article: "",
          name: "",
          category_id: categoryId,
          unit: "шт",
          sale_price: "0.00",
          min_stock: "0",
          is_active: true,
        }}
        layout="vertical"
        onFinish={async (values) => {
          try {
            const created = await createPart.mutateAsync(values);
            onCreated?.(created);
            notification.success({ message: "Позиция создана" });
            onClose();
          } catch (error) {
            applyApiFieldErrors(partCreateForm, error);
            notification.error({
              message: getApiErrorDetail(error, "Не удалось создать"),
            });
          }
        }}
      >
        <PartFormFields categoryOptions={categoryOptions} />
      </Form>
    </Modal>
  );
}
