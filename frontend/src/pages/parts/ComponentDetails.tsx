import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Upload,
} from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  downloadCatalogFile,
  useCatalogRegistry,
  useComponent,
  useUpdateComponent,
  useUploadComponentFile,
  type ComponentUpdate,
  type ParameterDefinition,
  type ParameterValue,
  type ParameterValueWrite,
} from "@/api/hooks/useComponents";
import type { Part } from "@/api/types";
import { notification } from "@/shared/feedback";

import { useAuth } from "@/auth/useAuth";
import { ComponentStock } from "./ComponentStock";
import { ComponentAlternatives } from "./ComponentAlternatives";
import { LabelEditor } from "./LabelEditor";
import { valueLabel } from "./parameterValue";

function ParameterEditor({
  definition,
  value,
  onSave,
  onClose,
  saving,
}: {
  definition: ParameterDefinition;
  value?: ParameterValue;
  onSave: (value: ParameterValueWrite) => Promise<void>;
  onClose: () => void;
  saving: boolean;
}) {
  const [form] = Form.useForm<ParameterValueWrite>();
  const numeric = definition.kind === "number" || definition.kind === "range";
  return (
    <Modal
      title={definition.name}
      open
      onOk={() => form.submit()}
      onCancel={onClose}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={saving}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ ...value, unit: definition.unit }}
        onFinish={(fields) =>
          onSave({
            ...fields,
            code: definition.code,
            number: fields.number || null,
            range_end: fields.range_end || null,
          })
        }
      >
        {numeric && (
          <>
            <Form.Item
              name="number"
              label={definition.kind === "range" ? "Нижняя граница" : "Значение"}
            >
              <Input inputMode="decimal" placeholder="Неизвестно" />
            </Form.Item>
            {definition.kind === "range" && (
              <Form.Item name="range_end" label="Верхняя граница">
                <Input inputMode="decimal" placeholder="Неизвестно" />
              </Form.Item>
            )}
            {definition.unit && (
              <Form.Item name="unit" label="Единица">
                <Select options={definition.compatible_units.map((unit) => ({ value: unit }))} />
              </Form.Item>
            )}
          </>
        )}
        {definition.kind === "text" && (
          <Form.Item name="text" label="Значение">
            <Input maxLength={255} placeholder="Неизвестно" />
          </Form.Item>
        )}
        {definition.kind === "enum" && (
          <Form.Item name="text" label="Значение">
            <Select allowClear options={definition.options.map((option) => ({ value: option }))} />
          </Form.Item>
        )}
        {definition.kind === "boolean" && (
          <Form.Item
            name="boolean"
            label="Значение"
            getValueProps={(current: boolean | null | undefined) => ({
              value: current == null ? undefined : String(current),
            })}
            normalize={(option?: string) => (option === undefined ? null : option === "true")}
          >
            <Select
              allowClear
              placeholder="Неизвестно"
              options={[
                { value: "true", label: "Да" },
                { value: "false", label: "Нет" },
              ]}
            />
          </Form.Item>
        )}
        <Form.Item name="source" label="Источник">
          <Input maxLength={255} />
        </Form.Item>
        <Form.Item name="conditions" label="Условия измерения">
          <Input maxLength={255} />
        </Form.Item>
        <Form.Item name="confidence" label="Уверенность, %">
          <InputNumber min={0} max={100} precision={0} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function ComponentDetails({
  part,
  editable,
  onClose,
}: {
  part: Part;
  editable: boolean;
  onClose: () => void;
}) {
  const { hasPermission } = useAuth();
  const includeInactive = !part.is_active;
  const detail = useComponent(part.id, includeInactive);
  const manufacturers = useCatalogRegistry("manufacturers");
  const mutation = useUpdateComponent(part.id, includeInactive);
  const upload = useUploadComponentFile(part.id, includeInactive);
  const [label, setLabel] = useState(false);
  const [editMetadata, setEditMetadata] = useState(false);
  const [parameter, setParameter] = useState<ParameterDefinition>();
  const [selected, setSelected] = useState<string>();

  async function save(update: ComponentUpdate, success: () => void) {
    try {
      await mutation.mutateAsync(update);
      notification.success({ message: "Карточка компонента обновлена" });
      success();
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось сохранить карточку") });
    }
  }

  const component = detail.data;
  const manufacturer = manufacturers.data?.find((item) => item.id === component?.manufacturer_id);
  const available = component?.definitions ?? [];

  return (
    <Drawer open width={700} title={part.name} onClose={onClose}>
      {detail.isLoading && <Spin />}
      {detail.error && (
        <Alert
          type="error"
          message={getApiErrorDetail(detail.error, "Не удалось открыть карточку")}
        />
      )}
      {component && (
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <Descriptions title="Компонент" column={2}>
            <Descriptions.Item label="SKU">{part.sku}</Descriptions.Item>
            <Descriptions.Item label="Артикул">{part.article}</Descriptions.Item>
            <Descriptions.Item label="MPN">{component.mpn || "—"}</Descriptions.Item>
            <Descriptions.Item label="Производитель">
              {manufacturer?.name ?? part.manufacturer_name ?? "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Корпус">{component.package || "—"}</Descriptions.Item>
            <Descriptions.Item label="Целевой остаток">
              {component.target_stock ?? "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Маркировки" span={2}>
              {component.markings.map((marking) => (
                <Tag key={marking}>{marking}</Tag>
              ))}
            </Descriptions.Item>
            <Descriptions.Item label="Места хранения" span={2}>
              {component.storage_locations
                .map((l) => l.warehouse_name + " / " + l.code)
                .join(", ") || "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Артикулы поставщиков" span={2}>
              {component.vendor_codes
                .map((v) => v.supplier_name + " · " + v.vendor_sku)
                .join(", ") || "—"}
            </Descriptions.Item>
          </Descriptions>
          <Button type="primary" onClick={() => setLabel(true)}>
            Этикетка 30 × 20 мм
          </Button>
          {label && <LabelEditor part={part} detail={component} onClose={() => setLabel(false)} />}
          {editable && (
            <Button onClick={() => setEditMetadata(true)}>Изменить данные компонента</Button>
          )}

          <Table<ParameterValue>
            title={() => "Технические параметры"}
            dataSource={component.parameters}
            rowKey={(entry) => entry.definition.code}
            pagination={false}
            size="small"
            locale={{ emptyText: "Характеристики отсутствуют" }}
            columns={[
              { title: "Параметр", render: (_, entry) => entry.definition.name },
              { title: "Значение", render: (_, entry) => valueLabel(entry) },
              {
                title: "Источник и условия",
                render: (_, entry) =>
                  [
                    entry.source,
                    entry.conditions,
                    entry.confidence === null ? "" : `${entry.confidence}%`,
                  ]
                    .filter(Boolean)
                    .join(" · ") || "—",
              },
            ]}
          />
          {editable && (
            <Space wrap>
              <Select
                aria-label="Параметр карточки"
                showSearch
                optionFilterProp="label"
                placeholder="Выберите параметр"
                value={selected}
                onChange={setSelected}
                style={{ minWidth: 250 }}
                options={available.map((item) => ({ value: item.code, label: item.name }))}
              />
              <Button
                disabled={!selected}
                onClick={() => setParameter(available.find((item) => item.code === selected))}
              >
                Задать значение
              </Button>
            </Space>
          )}

          {hasPermission("warehouse.view_stocklot") && part.is_active && (
            <ComponentStock part={part.id} />
          )}
          <ComponentAlternatives part={part.id} base={component.parameters} />
          <Table
            title={() => "Datasheet и фото"}
            dataSource={component.attachments}
            rowKey="id"
            pagination={{ pageSize: 10 }}
            size="small"
            locale={{ emptyText: "Файлы отсутствуют" }}
            columns={[
              { title: "Файл", dataIndex: "filename" },
              { title: "Версия", dataIndex: "version", width: 85 },
              {
                title: "",
                render: (_, item) => (
                  <Button
                    type="link"
                    onClick={() =>
                      void downloadCatalogFile(
                        `/parts/${part.id}/attachments/${item.id}/download/`,
                        item.filename,
                        includeInactive,
                      ).catch(() =>
                        notification.error({ message: "Файл недоступен для скачивания" }),
                      )
                    }
                  >
                    Скачать
                  </Button>
                ),
              },
            ]}
          />
          {editable && (
            <Upload
              accept=".pdf,.png,.jpg,.jpeg"
              showUploadList={false}
              beforeUpload={(file) => {
                void upload.mutateAsync(file).catch((error: unknown) =>
                  notification.error({
                    message: getApiErrorDetail(error, "Не удалось загрузить файл"),
                  }),
                );
                return false;
              }}
            >
              <Button loading={upload.isPending}>Загрузить файл</Button>
            </Upload>
          )}
          {editMetadata && (
            <Modal
              title="Данные компонента"
              open
              footer={null}
              onCancel={() => setEditMetadata(false)}
            >
              <Form<ComponentUpdate>
                initialValues={component}
                layout="vertical"
                onFinish={(fields) =>
                  save({ ...fields, manufacturer_id: fields.manufacturer_id ?? null }, () =>
                    setEditMetadata(false),
                  )
                }
              >
                <Form.Item name="manufacturer_id" label="Производитель">
                  <Select
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    options={manufacturers.data?.map((entry) => ({
                      value: entry.id,
                      label: entry.name,
                    }))}
                  />
                </Form.Item>
                <Form.Item name="mpn" label="MPN">
                  <Input maxLength={128} />
                </Form.Item>
                <Form.Item name="package" label="Корпус">
                  <Input maxLength={80} />
                </Form.Item>
                <Form.Item name="target_stock" label="Целевой остаток">
                  <InputNumber stringMode min={0} precision={3} />
                </Form.Item>
                <Form.Item name="markings" label="Маркировки">
                  <Select mode="tags" maxCount={30} />
                </Form.Item>
                <Button htmlType="submit" type="primary" loading={mutation.isPending}>
                  Сохранить
                </Button>
              </Form>
            </Modal>
          )}
          {parameter && (
            <ParameterEditor
              definition={parameter}
              value={component.parameters.find((item) => item.definition.code === parameter.code)}
              onSave={(item) => save({ parameters: [item] }, () => setParameter(undefined))}
              onClose={() => setParameter(undefined)}
              saving={mutation.isPending}
            />
          )}
        </Space>
      )}
    </Drawer>
  );
}
