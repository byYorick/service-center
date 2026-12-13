import { Button, Form, Input, Modal, Select, Space } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  useCatalogRegistry,
  useCatalogUnits,
  useRegisterCatalogItem,
  type ParameterDefinitionWrite,
} from "@/api/hooks/useComponents";
import { notification } from "@/shared/feedback";

const PARAMETER_KINDS = {
  number: "Число",
  range: "Диапазон",
  enum: "Список",
  boolean: "Да/нет",
  text: "Текст",
};

export type CategoryOption = { value: number; label: string };

import { CATALOG_FILTER_KEYS } from "./componentFilters";

import { StorageLocationSelect } from "@/pages/stock/StorageLocationSelect";

export function ComponentFilter({
  values,
  onChange,
  onClose,
}: {
  values: Record<string, string>;
  onChange: (filters: Record<string, string | null>) => void;
  onClose: () => void;
}) {
  const [form] = Form.useForm();
  const code = Form.useWatch<string>("parameter", form);
  const definitions = useCatalogRegistry("part-parameter-definitions");
  const manufacturers = useCatalogRegistry("manufacturers");
  const selected = definitions.data?.find((entry) => entry.code === code);
  const numeric = selected?.kind === "number" || selected?.kind === "range";

  return (
    <Modal
      title="Фильтры компонентов"
      open
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Применить"
      cancelText="Отмена"
      footer={(_, { OkBtn, CancelBtn }) => (
        <Space>
          <Button
            onClick={() =>
              onChange(Object.fromEntries(CATALOG_FILTER_KEYS.map((key) => [key, null])))
            }
          >
            Сбросить
          </Button>
          <CancelBtn />
          <OkBtn />
        </Space>
      )}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={values}
        onFinish={(fields) =>
          onChange(
            Object.fromEntries(
              CATALOG_FILTER_KEYS.map((key) => [key, String(fields[key] ?? "").trim() || null]),
            ),
          )
        }
      >
        <Form.Item name="identifier" label="Точный SKU, MPN или маркировка">
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item name="manufacturer" label="Производитель">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            options={manufacturers.data?.map((entry) => ({
              value: String(entry.id),
              label: entry.name,
            }))}
          />
        </Form.Item>
        <Form.Item name="package" label="Корпус">
          <Input maxLength={80} />
        </Form.Item>
        <Form.Item name="available_only" label="Наличие">
          <Select
            allowClear
            options={[{ value: "true", label: "Есть свободный собственный остаток" }]}
          />
        </Form.Item>
        <Form.Item
          name="stock_location"
          label="Место хранения"
          getValueProps={(id?: string) => ({ value: id ? Number(id) : undefined })}
        >
          <StorageLocationSelect />
        </Form.Item>
        <Form.Item name="parameter" label="Технический параметр">
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            onChange={() =>
              form.setFieldsValue({
                parameter_min: undefined,
                parameter_max: undefined,
                parameter_unit: undefined,
                parameter_value: undefined,
              })
            }
            options={definitions.data?.map((entry) => ({
              value: entry.code,
              label: `${entry.name} (${entry.code})`,
            }))}
          />
        </Form.Item>
        {selected && numeric && (
          <>
            <Form.Item name="parameter_min" label="От" preserve={false}>
              <Input inputMode="decimal" />
            </Form.Item>
            <Form.Item name="parameter_max" label="До" preserve={false}>
              <Input inputMode="decimal" />
            </Form.Item>
            {selected.unit && (
              <Form.Item name="parameter_unit" label="Единица" preserve={false}>
                <Select
                  allowClear
                  placeholder={selected.unit}
                  options={selected.compatible_units.map((unit) => ({ value: unit }))}
                />
              </Form.Item>
            )}
          </>
        )}
        {selected && !numeric && (
          <Form.Item name="parameter_value" label="Значение" preserve={false}>
            {selected.kind === "text" ? (
              <Input />
            ) : (
              <Select
                allowClear
                options={
                  selected.kind === "enum"
                    ? selected.options.map((value) => ({ value, label: value }))
                    : [
                        { value: "true", label: "Да" },
                        { value: "false", label: "Нет" },
                      ]
                }
              />
            )}
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

export function ComponentRegistries({
  categories,
  onClose,
}: {
  categories: CategoryOption[];
  onClose: () => void;
}) {
  const [registry, setRegistry] = useState<"manufacturers" | "part-parameter-definitions">(
    "manufacturers",
  );
  const [form] = Form.useForm<ParameterDefinitionWrite>();
  const mutation = useRegisterCatalogItem();
  const isParameter = registry === "part-parameter-definitions";
  const units = useCatalogUnits(isParameter);
  const kind = Form.useWatch("kind", form);
  const numeric = kind === "number" || kind === "range";

  return (
    <Modal
      title="Справочники компонентов"
      open
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Добавить"
      cancelText="Отмена"
      confirmLoading={mutation.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={async (entry) => {
          try {
            await mutation.mutateAsync(
              registry === "manufacturers"
                ? { registry, payload: { name: entry.name } }
                : { registry, payload: { ...entry, unit: numeric ? (entry.unit ?? "") : "" } },
            );
            notification.success({ message: "Справочник обновлён" });
            onClose();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось сохранить") });
          }
        }}
      >
        <Form.Item label="Справочник">
          <Select
            aria-label="Справочник"
            value={registry}
            onChange={(value) => {
              form.resetFields();
              setRegistry(value);
            }}
            options={[
              { value: "manufacturers", label: "Производители" },
              { value: "part-parameter-definitions", label: "Технические параметры" },
            ]}
          />
        </Form.Item>
        <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
          <Input maxLength={120} />
        </Form.Item>
        {isParameter && (
          <>
            <Form.Item name="code" label="Код параметра" rules={[{ required: true }]}>
              <Input maxLength={64} />
            </Form.Item>
            <Form.Item name="kind" label="Тип" rules={[{ required: true }]}>
              <Select
                options={Object.entries(PARAMETER_KINDS).map(([value, label]) => ({
                  value,
                  label,
                }))}
              />
            </Form.Item>
            {numeric && (
              <Form.Item name="unit" label="Каноническая единица" preserve={false}>
                <Select
                  allowClear
                  placeholder="Без единицы"
                  options={units.data?.units?.filter(Boolean).map((value) => ({ value }))}
                />
              </Form.Item>
            )}
            {kind === "enum" && (
              <Form.Item
                name="options"
                label="Варианты"
                preserve={false}
                rules={[{ required: true }]}
              >
                <Select mode="tags" placeholder="Введите вариант и нажмите Enter" />
              </Form.Item>
            )}
            <Form.Item name="category_id" label="Категория">
              <Select
                allowClear
                showSearch
                optionFilterProp="label"
                placeholder="Все"
                options={categories}
              />
            </Form.Item>
          </>
        )}
      </Form>
    </Modal>
  );
}
