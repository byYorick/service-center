import {
  Alert,
  AutoComplete,
  Button,
  Col,
  Form,
  Input,
  Modal,
  Row,
  Segmented,
  Select,
  Spin,
  Switch,
  Typography,
} from "antd";
import { LabelEditor } from "./LabelEditor";
import { useAuth } from "@/auth/useAuth";
import { PrinterOutlined } from "@ant-design/icons";
import { useState, useRef } from "react";
import { useCreatePart, useUpdatePart } from "@/api/hooks/useParts";
import { usePartCategories } from "@/api/hooks/usePartCategories";
import { useCatalogRegistry, useComponent } from "@/api/hooks/useComponents";
import type { Part, PartWrite } from "@/api/types";
import type { components } from "@/api/generated/schema";
import { getApiErrorDetail } from "@/api/errors";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";
import { applyApiFieldErrors } from "@/shared/form";
import { StorageLocationSelect } from "../stock/StorageLocationSelect";
import { ReadMarking } from "./MarkingRecognitionDialog";
import { PartSpecs } from "./PartSpecs";
import { initialSpecs, parameterChanges } from "./partParameters";
import "./PartForm.css";
import { lineage } from "./categoryPath";

const addressOptions = [
  { value: "existing", label: "Выбрать" },
  { value: "manual", label: "Вручную" },
  { value: "auto", label: "По категории" },
  { value: "resistance", label: "По номиналу" },
] as const;
type AddressMode = (typeof addressOptions)[number]["value"];

type Detail = components["schemas"]["ComponentDetail"];
type Props = {
  categoryId?: number | null;
  supplierId?: number;
  onClose: () => void;
  onCreated?: (part: Part) => void;
};
type Values = PartWrite & {
  mpn: string;
  manufacturer: string;
  package: string;
  markings: string[];
  target_stock: string | null;
  codes: { supplier_id?: number; vendor_sku?: string }[];
  locations: (number | undefined)[];
};

export function EditPartDialog({ part, onClose }: { part: Part; onClose: () => void }) {
  const detail = useComponent(part.id, !part.is_active);
  if (!detail.data)
    return (
      <Modal title="Карточка позиции" open onCancel={onClose} footer={null}>
        {detail.error ? <Alert type="error" message={getApiErrorDetail(detail.error)} /> : <Spin />}
      </Modal>
    );
  return (
    <CreatePartDialog
      onClose={onClose}
      part={part}
      detail={detail.data}
      categoryId={part.category_id}
    />
  );
}

function SavedLabel({ part, onClose }: { part: Part; onClose: () => void }) {
  const detail = useComponent(part.id, !part.is_active);
  if (!detail.data)
    return (
      <Modal title={"Позиция сохранена · " + part.article} open footer={null} onCancel={onClose}>
        {detail.error ? (
          <Alert
            type="error"
            message={getApiErrorDetail(detail.error)}
            action={<Button onClick={() => void detail.refetch()}>Повторить</Button>}
          />
        ) : (
          <Spin />
        )}
      </Modal>
    );
  return <LabelEditor part={part} detail={detail.data} onClose={onClose} />;
}

const normalize = (value: string) => value.trim().replace(",", ".");
export function CreatePartDialog({
  categoryId,
  supplierId,
  onClose,
  onCreated,
  part,
  detail,
}: Props & { part?: Part; detail?: Detail }) {
  const [form] = Form.useForm<Values>();
  const create = useCreatePart();
  const { hasPermission } = useAuth();
  const [saved, setSaved] = useState<Part>();
  const printing = useRef(false);
  const saving = useRef(false);
  const update = useUpdatePart();
  const categories = usePartCategories({ page_size: 200 });
  const definitions = useCatalogRegistry("part-parameter-definitions");
  const manufacturers = useCatalogRegistry("manufacturers");
  const [specs, setSpecs] = useState(() => initialSpecs(detail?.parameters ?? []));
  const [addressMode, setAddressMode] = useState<AddressMode>("existing");
  const canCreateCell =
    hasPermission("warehouse.add_stockmovement") && hasPermission("warehouse.view_stocklot");
  const [manual, setManual] = useState(!!part);
  const category = Form.useWatch("category_id", form);
  const mpn = Form.useWatch("mpn", form);
  const housing = Form.useWatch("package", form);
  const list = categories.data?.results ?? [];
  const path = lineage(list, category);
  const prefix =
    path.find((c) => c.prefix)?.prefix || (path.length ? "P" + path[path.length - 1].id : "");
  const template = path.flatMap((c) => c.template);
  const registry = definitions.data ?? [];
  const fields = [
    ...registry
      .filter((d) => template.includes(d.code))
      .sort((a, b) => template.indexOf(a.code) - template.indexOf(b.code)),
    ...registry.filter(
      (d) =>
        !template.includes(d.code) &&
        (path.some((c) => c.id === d.category_id) ||
          detail?.parameters.some((v) => v.definition.code === d.code)),
    ),
  ];
  const resistor = prefix === "R" && fields.some((field) => field.code === "sc_r");
  const resistance = specs.sc_r;
  const suggested = [
    path[0]?.name,
    mpn,
    ...fields
      .filter((d) => d.code !== "sc_temp")
      .flatMap((d) => {
        const v = specs[d.code];
        return v?.raw.trim()
          ? [[v.raw.trim(), v.end ? "– " + v.end : "", v.unit].filter(Boolean).join(" ")]
          : [];
      }),
    housing,
  ]
    .filter(Boolean)
    .join(" ")
    .slice(0, 255);
  const defaultCodes = detail?.vendor_codes.length
    ? detail.vendor_codes
    : [{ supplier_id: supplierId }];
  async function save(values: Values) {
    if (saving.current) return;
    saving.current = true;
    const print = printing.current;
    printing.current = false;
    try {
      const vendor_codes = (values.codes ?? []).flatMap((row) => {
        const vendor_sku = row?.vendor_sku?.trim();
        if (!vendor_sku) return [];
        if (!row.supplier_id) throw new Error("Выберите поставщика для артикула " + vendor_sku);
        return [{ supplier_id: row.supplier_id, vendor_sku }];
      });
      if (addressMode === "resistance" && (!resistor || !resistance?.raw.trim())) {
        throw new Error("Заполните «Сопротивление» в характеристиках резистора.");
      }
      const payload: PartWrite = {
        name: manual ? values.name.trim() : suggested,
        category_id: values.category_id,
        ...(addressMode === "manual" ? { cell_code: values.cell_code?.trim().toUpperCase() } : {}),
        ...(addressMode === "auto" ? { generate_cell: true } : {}),
        unit: values.unit?.trim() || "шт",
        sale_price: values.sale_price || "0",
        min_stock: values.min_stock || "0",
        is_active: values.is_active ?? true,
        card: {
          vendor_codes,
          ...(addressMode === "resistance" ? { cell_by_resistance: true } : {}),
          manufacturer_name: values.manufacturer ?? "",
          location_ids:
            addressMode === "existing"
              ? (values.locations ?? []).filter((id): id is number => !!id)
              : [],
          component: {
            mpn: values.mpn ?? "",
            package: values.package ?? "",
            markings: values.markings ?? [],
            target_stock: values.target_stock || null,
            parameters: parameterChanges(fields, specs, detail?.parameters ?? []),
          },
        },
      };
      if (!payload.name) throw new Error("Укажите наименование");
      const result = part
        ? await update.mutateAsync({ id: part.id, ...payload })
        : await create.mutateAsync(payload);
      if (!part) onCreated?.(result);
      const codes = result.cell_codes;
      notification.success({
        message: part ? "Позиция обновлена" : "Позиция создана",
        description: codes.length ? "Адрес хранения — " + codes.join(", ") : undefined,
      });
      if (print) setSaved(result);
      else onClose();
    } catch (error) {
      saving.current = false;
      applyApiFieldErrors(form, error);
      notification.error({ message: getApiErrorDetail(error, "Не удалось сохранить позицию") });
    }
  }
  if (saved) return <SavedLabel part={saved} onClose={onClose} />;
  const busy = create.isPending || update.isPending;
  const disabled = !definitions.data || !categories.data || busy;
  return (
    <Modal
      title={part ? "Изменить позицию · " + part.article : "Новая позиция"}
      open
      width={960}
      centered
      onCancel={() => {
        if (!busy) onClose();
      }}
      footer={(_, { OkBtn, CancelBtn }) => (
        <div className="part-actions">
          <CancelBtn />
          {hasPermission("printing.add_printjob") && (
            <Button
              disabled={disabled}
              icon={<PrinterOutlined />}
              onClick={() => {
                printing.current = true;
                form.submit();
              }}
            >
              {part ? "Сохранить и печатать" : "Создать и печатать"}
            </Button>
          )}
          <OkBtn />
        </div>
      )}
      onOk={() => {
        printing.current = false;
        form.submit();
      }}
      okText={part ? "Сохранить" : "Создать"}
      cancelText="Отмена"
      confirmLoading={create.isPending || update.isPending}
      okButtonProps={{ disabled: !definitions.data || !categories.data }}
      styles={{ body: { maxHeight: "calc(100dvh - 170px)", overflowY: "auto", paddingRight: 8 } }}
    >
      {(categories.isError || definitions.isError) && (
        <Alert type="error" message="Справочник не загрузился. Откройте форму повторно." />
      )}
      <Form
        className="part-form"
        layout="vertical"
        form={form}
        onFinish={save}
        onFinishFailed={() => {
          printing.current = false;
        }}
        initialValues={{
          category_id: categoryId,
          name: part?.name,
          unit: part?.unit ?? "шт",
          sale_price: part?.sale_price ?? "0.00",
          min_stock: part?.min_stock ?? "0",
          is_active: part?.is_active ?? true,
          mpn: detail?.mpn,
          package: detail?.package,
          manufacturer: part?.manufacturer_name,
          markings: detail?.markings ?? [],
          target_stock: detail?.target_stock,
          codes: defaultCodes,
          locations: detail?.storage_locations.length
            ? detail.storage_locations.map((l) => l.id)
            : [undefined],
        }}
      >
        <Row gutter={16}>
          <Col xs={24} md={10}>
            <Form.Item
              name="category_id"
              label="Категория"
              rules={[{ required: true, message: "Выберите категорию" }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="Поиск по категории"
                onChange={() => {
                  if (addressMode === "resistance") setAddressMode("existing");
                }}
                loading={categories.isLoading}
                options={list
                  .filter((c) => c.is_active || c.id === categoryId)
                  .map((c) => ({
                    value: c.id,
                    label: lineage(list, c.id)
                      .reverse()
                      .filter((n) => n.parent_id || n.id === c.id)
                      .map((n) => n.name)
                      .join(" / "),
                  }))}
              />
            </Form.Item>
          </Col>
          <Col xs={24} md={14}>
            <div className="part-name">
              <label htmlFor="part-title">Наименование</label>
              <Button type="link" size="small" disabled={!manual} onClick={() => setManual(false)}>
                {manual ? "Собрать заново" : "Автоматически"}
              </Button>
            </div>
            <Form.Item
              name="name"
              getValueProps={(value) => ({ value: manual ? value : suggested })}
              rules={
                manual ? [{ required: true, whitespace: true, message: "Введите название" }] : []
              }
            >
              <Input
                id="part-title"
                aria-label="Наименование"
                placeholder="Собирается из характеристик"
                onChange={() => setManual(true)}
                maxLength={255}
              />
            </Form.Item>
          </Col>
        </Row>
        <div className="part-address">
          {" "}
          <Typography.Title level={5}>Ячейка хранения</Typography.Title>
          {canCreateCell && (!part || resistor) && (
            <Segmented
              className="part-cell-mode"
              aria-label="Способ выбора ячейки"
              value={addressMode}
              onChange={setAddressMode}
              options={addressOptions.filter(({ value }) => {
                if (value === "resistance") return resistor;
                return value === "existing" || !part;
              })}
            />
          )}
          {addressMode === "resistance" && (
            <div>
              <Typography.Text strong>
                {resistance?.raw.trim()
                  ? `Основной склад · ${resistance.raw.trim()} ${resistance.unit || "Ω"}`
                  : "Укажите сопротивление в характеристиках ниже."}
              </Typography.Text>
              <div>
                Для одного номинала найдём или создадим общую ячейку. Для каждого корпуса сохраните
                отдельную карточку.
              </div>
              {part && <div>Заменим адреса в карточке. Партии останутся на прежних местах.</div>}
            </div>
          )}
          {addressMode === "manual" && (
            <>
              <Form.Item
                name="cell_code"
                label="Адрес ячейки"
                style={{ marginBottom: 6 }}
                rules={[
                  { required: true, whitespace: true, message: "Введите адрес ячейки" },
                  {
                    transform: (value: string) => value?.trim(),
                    pattern: /^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$/,
                    message:
                      "Начните с цифры или латинской буквы. Допустимы точка, дефис и подчёркивание.",
                  },
                ]}
              >
                <Input
                  maxLength={40}
                  placeholder="Например, A-02-15"
                  style={{ textTransform: "uppercase" }}
                />
              </Form.Item>
              <Typography.Text type="secondary">
                На основном складе найдём ячейку с этим кодом или создадим новую.
              </Typography.Text>
            </>
          )}
          {addressMode === "auto" && (
            <div>
              {category ? (
                <>
                  <Typography.Text strong>Основной склад · {prefix}-…</Typography.Text>
                  <div>
                    При сохранении создадим первую свободную ячейку в серии {prefix}-001, {prefix}
                    -002, {prefix}-003…
                  </div>
                </>
              ) : (
                "Сначала выберите категорию номенклатуры."
              )}
            </div>
          )}
          {addressMode === "existing" && (
            <Form.List name="locations">
              {(rows, { add, remove }) => (
                <>
                  {rows.map(({ key, name }) => (
                    <div className="part-row" key={key}>
                      <Form.Item name={name}>
                        <StorageLocationSelect
                          label="Место хранения"
                          allowedKinds={["cell", "bin", "shelf", "cabinet"]}
                          placeholder="Выберите ячейку или отсканируйте её код"
                        />
                      </Form.Item>
                      <Button type="text" aria-label="Убрать адрес" onClick={() => remove(name)}>
                        ×
                      </Button>
                    </div>
                  ))}
                  <Button size="small" onClick={() => add()}>
                    + Адрес
                  </Button>{" "}
                  <Typography.Text type="secondary">
                    Адрес сохранится в карточке и на этикетке. Остатки не перемещаются.
                  </Typography.Text>
                </>
              )}
            </Form.List>
          )}
        </div>{" "}
        <Row gutter={[20, 12]}>
          <Col xs={24} md={11}>
            <Typography.Title level={5}>Данные детали</Typography.Title>
            <Row gutter={12}>
              <Col span={12}>
                <Form.Item name="manufacturer" label="Производитель">
                  <AutoComplete
                    options={manufacturers.data?.map((m) => ({ value: m.name }))}
                    filterOption={(s, o) => !!o?.value.toLowerCase().includes(s.toLowerCase())}
                  >
                    <Input maxLength={120} />
                  </AutoComplete>
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="mpn" label="Номер производителя">
                  <Input placeholder="MPN" maxLength={128} />
                </Form.Item>
              </Col>
              <Col span={10}>
                <Form.Item name="package" label="Корпус">
                  <Input maxLength={80} placeholder="0805, SOT-23" />
                </Form.Item>
              </Col>
              <Col span={14}>
                <Form.Item name="markings" label="Маркировки">
                  <Select
                    mode="tags"
                    maxCount={30}
                    placeholder="Вводите через Enter"
                    open={false}
                  />
                </Form.Item>
              </Col>
            </Row>
            <ReadMarking
              read={() => form.getFieldValue("markings")}
              write={(values) => form.setFieldValue("markings", values)}
            />
            <Typography.Title level={5}>Артикулы поставщиков</Typography.Title>
            <Form.List name="codes">
              {(rows, { add, remove }) => (
                <>
                  {rows.map(({ key, name }) => (
                    <div className="part-row codes" key={key}>
                      <Form.Item name={[name, "supplier_id"]}>
                        <EntitySelect
                          ariaLabel="Поставщик детали"
                          entity="supplier"
                          extraOptions={detail?.vendor_codes.map((c) => ({
                            value: c.supplier_id,
                            label: c.supplier_name,
                          }))}
                        />
                      </Form.Item>
                      <Form.Item name={[name, "vendor_sku"]}>
                        <Input
                          aria-label="Артикул поставщика"
                          placeholder="Артикул"
                          maxLength={128}
                        />
                      </Form.Item>
                      <Button
                        aria-label="Убрать поставщика"
                        type="text"
                        onClick={() => remove(name)}
                      >
                        ×
                      </Button>
                    </div>
                  ))}
                  <Button type="dashed" block onClick={() => add({})}>
                    + Поставщик
                  </Button>
                </>
              )}
            </Form.List>
            {!part && (
              <Typography.Text type="secondary">
                Внутренний номер присвоится при сохранении
                {path[0]?.prefix ? " · " + path[0].prefix + "-…" : ""}
              </Typography.Text>
            )}
          </Col>
          <Col xs={24} md={13}>
            <div className="part-specs">
              <Typography.Title level={5}>Характеристики</Typography.Title>
              <Typography.Text type="secondary">
                Кнопка «＋» у поля открывает источник, условия и достоверность.
              </Typography.Text>
              {category ? (
                <PartSpecs fields={fields} category={category} specs={specs} onChange={setSpecs} />
              ) : (
                <Typography.Text type="secondary">
                  Выберите категорию, чтобы увидеть поля детали.
                </Typography.Text>
              )}
            </div>
          </Col>
        </Row>
        <Row gutter={12} style={{ marginTop: 16 }}>
          <Col xs={12} md={5}>
            <Form.Item name="unit" label="Ед. изм.">
              <Input maxLength={16} />
            </Form.Item>
          </Col>
          <Col xs={12} md={6}>
            <Form.Item name="sale_price" normalize={normalize} label="Цена продажи">
              <Input inputMode="decimal" suffix="₽" />
            </Form.Item>
          </Col>
          <Col xs={12} md={5}>
            <Form.Item name="min_stock" normalize={normalize} label="Мин. остаток">
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          <Col xs={12} md={5}>
            <Form.Item name="target_stock" normalize={normalize} label="Целевой запас">
              <Input inputMode="decimal" />
            </Form.Item>
          </Col>
          {part && (
            <Col span={3}>
              <Form.Item name="is_active" label="Активна" valuePropName="checked">
                <Switch />
              </Form.Item>
            </Col>
          )}
        </Row>
      </Form>
    </Modal>
  );
}
