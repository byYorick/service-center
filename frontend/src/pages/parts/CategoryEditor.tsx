import { Alert, Button, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { useCatalogRegistry } from "@/api/hooks/useComponents";
import { useCreatePartCategory, useUpdatePartCategory } from "@/api/hooks/usePartCategories";
import type { PartCategory, PartCategoryWrite } from "@/api/types";
import { getApiErrorDetail } from "@/api/errors";
import { notification } from "@/shared/feedback";
import { applyApiFieldErrors } from "@/shared/form";
import { lineage, categoryPath } from "./categoryPath";

export function CategoryEditor({
  categories,
  category,
  parent,
  close,
  saved,
}: {
  categories: PartCategory[];
  category?: PartCategory;
  parent?: number;
  close: () => void;
  saved: (id: number) => void;
}) {
  const [form] = Form.useForm<PartCategoryWrite>();
  const create = useCreatePartCategory();
  const update = useUpdatePartCategory();
  const definitions = useCatalogRegistry("part-parameter-definitions");
  const parentId = Form.useWatch("parent_id", form);
  const template = Form.useWatch("template", form) ?? [];
  const path = lineage(categories, parentId);
  const source = definitions.data ?? [];
  const inherited = new Set(path.flatMap((c) => c.template));
  const local = source.filter((d) => d.category_id != null && d.category_id === category?.id);
  const inheritedFields = source.filter(
    (d) => inherited.has(d.code) || path.some((c) => c.id === d.category_id),
  );
  const allowed = categories.filter(
    (c) =>
      (c.is_active || c.id === category?.parent_id) &&
      !lineage(categories, c.id).some((a) => a.id === category?.id),
  );
  const busy = create.isPending || update.isPending;
  function move(index: number, offset: number) {
    const next = [...template];
    next.splice(index + offset, 0, ...next.splice(index, 1));
    form.setFieldValue("template", next);
  }
  return (
    <Modal
      title={category ? "Изменить категорию" : "Новая категория"}
      open
      width={660}
      okText={category ? "Сохранить" : "Создать"}
      cancelText="Отмена"
      onCancel={close}
      confirmLoading={busy}
      onOk={() => form.submit()}
    >
      <Form
        layout="vertical"
        form={form}
        initialValues={{
          name: category?.name,
          parent_id: category ? category.parent_id : parent,
          template: category?.template ?? [],
        }}
        onFinish={async (values) => {
          const payload = {
            ...values,
            parent_id: values.parent_id ?? null,
            template: values.template ?? [],
          };
          try {
            const result = category
              ? await update.mutateAsync({ id: category.id, ...payload })
              : await create.mutateAsync(payload);
            notification.success({
              message: category ? "Категория обновлена" : "Категория создана",
            });
            saved(result.id);
          } catch (e) {
            applyApiFieldErrors(form, e);
            notification.error({ message: getApiErrorDetail(e, "Не удалось сохранить категорию") });
          }
        }}
      >
        <Form.Item
          name="name"
          label="Наименование"
          rules={[{ required: true, whitespace: true, message: "Введите название категории" }]}
        >
          <Input maxLength={255} />
        </Form.Item>
        <Form.Item name="parent_id" label="Родитель" extra="Очистите поле для переноса в корень.">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="Корень"
            options={allowed.map((c) => ({ value: c.id, label: categoryPath(categories, c.id) }))}
          />
        </Form.Item>
        <Typography.Title level={5}>Шаблон карточки</Typography.Title>
        {definitions.error && <Alert type="error" message={getApiErrorDetail(definitions.error)} />}
        <Form.Item
          label="Поля шаблона"
          name="template"
          extra="Порядок полей влияет на автоматическое название. Уже введённые значения сохранятся."
        >
          <Select
            mode="multiple"
            showSearch
            optionFilterProp="label"
            maxTagCount={2}
            placeholder="Выберите параметры из справочника"
            loading={definitions.isLoading}
            options={source
              .filter((d) => d.category_id == null)
              .map((d) => ({
                label: [d.name, d.unit, d.code].filter(Boolean).join(" · "),
                value: d.code,
                disabled: inherited.has(d.code) && !template.includes(d.code),
              }))}
          />
        </Form.Item>
        {template.map((code, i) => {
          const d = source.find((item) => item.code === code);
          const name = d?.name ?? code;
          return (
            <div className="template-line" key={code}>
              <span>
                {i + 1}. {name} {d?.unit}
              </span>
              <Button
                size="small"
                aria-label={"Выше · " + name}
                disabled={!i}
                onClick={() => move(i, -1)}
              >
                ↑
              </Button>
              <Button
                size="small"
                aria-label={"Ниже · " + name}
                disabled={i === template.length - 1}
                onClick={() => move(i, 1)}
              >
                ↓
              </Button>
              <Button
                size="small"
                type="text"
                danger
                aria-label={"Убрать · " + name}
                onClick={() =>
                  form.setFieldValue(
                    "template",
                    template.filter((c) => c !== code),
                  )
                }
              >
                ×
              </Button>
            </div>
          );
        })}
        {[
          { label: "Параметры этой категории", fields: local },
          { label: "Унаследовано от родителей", fields: inheritedFields },
        ].map(({ label, fields }) =>
          fields.length > 0 ? (
            <div key={label} style={{ marginTop: 16 }}>
              <p>{label}</p>
              <Space wrap>
                {fields.map((d) => (
                  <Tag key={d.code}>
                    {d.name} {d.unit}
                  </Tag>
                ))}
              </Space>
            </div>
          ) : null,
        )}
      </Form>
    </Modal>
  );
}
