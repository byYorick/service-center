import { useState } from "react";
import {
  Alert,
  Button,
  Checkbox,
  Empty,
  Input,
  Modal,
  Pagination,
  Select,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import { SearchOutlined } from "@ant-design/icons";
import type { Part } from "@/api/types";
import { useCatalogRegistry, useComponent } from "@/api/hooks/useComponents";
import { usePartCategories } from "@/api/hooks/usePartCategories";
import {
  useLinkVendorCode,
  usePurchaseOptions,
  usePurchaseSupplier,
  type PurchaseOption,
} from "@/api/hooks/usePurchaseOptions";
import { getApiErrorDetail } from "@/api/errors";
import { formatQuantity } from "@/shared/quantity";
import { notification } from "@/shared/feedback";
import { RoleGate } from "@/components/RoleGate";
import { PERM_CHANGE_PART } from "@/shared/permissions";
import { valueLabel } from "../parts/parameterValue";
import "./PurchasePicker.css";

const qty = (s: string) => formatQuantity(s).replace(".", ",");
function stockText({ stock, part }: PurchaseOption) {
  return stock
    ? "Свободно " + qty(stock.available) + " из " + qty(stock.quantity) + " " + part.unit
    : "Нет доступа к остаткам";
}
function addressText(item: NonNullable<PurchaseOption["stock"]>["locations"][number]) {
  if (item.kind === "unplaced") return "Без размещения";
  if (item.kind === "repair") return "В ремонте";
  if (item.kind === "quarantine") return "Карантин";
  return item.code;
}
function supplierCodes(row: PurchaseOption, supplier?: number) {
  return row.vendor_codes
    .filter((c) => !supplier || c.supplier_id === supplier)
    .map((c) => c.supplier_name + " · " + c.vendor_sku)
    .join(", ");
}
function describe(p: Part) {
  return p.article + " — " + p.name;
}

type QuickProps = {
  id?: string;
  value?: number;
  onChange?: (id: number | undefined) => void;
  selectedLabel?: string;
  supplier?: number;
  onPick: (part: Part) => void;
  onCompare: (search: string) => void;
};
export function QuickPartSelect({
  id,
  value,
  onChange,
  selectedLabel,
  supplier,
  onPick,
  onCompare,
}: QuickProps) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const list = usePurchaseOptions({ q, supplier, page_size: 15 }, open);
  const rows = list.data?.results ?? [];
  return (
    <Select<number>
      id={id}
      aria-label="Номенклатура"
      value={value ?? undefined}
      showSearch
      allowClear
      filterOption={false}
      placeholder="Артикул, маркировка"
      virtual={false}
      onOpenChange={(visible) => {
        setOpen(visible);
        if (!visible) setQ("");
      }}
      searchValue={q}
      onSearch={setQ}
      loading={list.isFetching}
      labelRender={({ label }) => selectedLabel || label}
      options={rows.map((row) => ({ value: row.part.id, label: describe(row.part) }))}
      onChange={(next) => {
        onChange?.(next);
        const part = rows.find((r) => r.part.id === next)?.part;
        if (part) onPick(part);
        setQ("");
      }}
      popupMatchSelectWidth={Math.min(570, window.innerWidth - 36)}
      notFoundContent={
        list.isError ? (
          "Не удалось загрузить детали"
        ) : list.isFetching ? (
          <Spin size="small" />
        ) : (
          "Ничего не найдено"
        )
      }
      popupRender={(menu) => (
        <>
          {menu}
          <Button
            block
            type="link"
            aria-label="Уточнить характеристики"
            icon={<SearchOutlined aria-hidden />}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              onCompare(q);
              setOpen(false);
              setQ("");
            }}
          >
            Уточнить характеристики
          </Button>
        </>
      )}
      open={open}
      optionRender={(option, { index }) => {
        const row = rows[index];
        if (!row) return option.label;
        const codes = supplierCodes(row, supplier);
        return (
          <div className="quick-part">
            <b>{describe(row.part)}</b>
            <div className="quick-available">
              {stockText(row)}
              {row.stock?.locations.length ? " · " : ""}
              {row.stock?.locations
                .map((loc) => addressText(loc) + " · " + qty(loc.available))
                .join(" / ")}
            </div>
            <span>
              {[codes, row.markings.join(", "), row.part.mpn, row.part.package]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </div>
        );
      }}
    />
  );
}

type PanelProps = {
  supplier?: number;
  initialSearch: string;
  onClose: () => void;
  onChoose: (part: Part) => void;
};
export function PurchasePicker({ supplier, initialSearch, onClose, onChoose }: PanelProps) {
  const [q, setQ] = useState(initialSearch);
  const [allVendors, setAllVendors] = useState(false);
  const activeSupplier = allVendors ? undefined : supplier;
  const [category, setCategory] = useState<number>();
  const [housing, setHousing] = useState("");
  const [code, setCode] = useState<string>();
  const [unit, setUnit] = useState<string>();
  const [value, setValue] = useState("");
  const [page, setPage] = useState(1);
  const categories = usePartCategories({ page_size: 200 });
  const definitions = useCatalogRegistry("part-parameter-definitions");
  const template = categories.data?.results.find((c) => c.id === category)?.template ?? [];
  const definition = definitions.data?.find((d) => d.code === code);
  const numeric = definition?.kind === "number" || definition?.kind === "range";
  const number = value.trim().replace(",", ".");
  const invalid = numeric && number !== "" && !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(number);
  const list = usePurchaseOptions(
    {
      q: q.trim(),
      supplier: activeSupplier,
      category,
      package: housing.trim(),
      page,
      page_size: 3,
      parameter: code,
      ...(numeric
        ? {
            parameter_min: number,
            parameter_max: number,
            parameter_unit: number ? unit : undefined,
          }
        : { parameter_value: value.trim() }),
    },
    !invalid,
  );
  const rows = list.data?.results ?? [];
  function changeParameter(next?: string) {
    setPage(1);
    setCode(next);
    setValue("");
    setUnit(undefined);
  }
  function reset() {
    setQ("");
    setCategory(undefined);
    setHousing("");
    setAllVendors(false);
    changeParameter();
  }
  const keys = [...new Set(rows.flatMap((r) => r.parameters.map((p) => p.definition.code)))];
  const comparison = keys.map((key) => {
    const params = rows.map((row) => row.parameters.find((p) => p.definition.code === key));
    const values = params.map((entry) => (entry ? valueLabel(entry) : "—"));
    return {
      key,
      name: params.find(Boolean)?.definition.name,
      values,
      different: new Set(values).size > 1,
    };
  });
  return (
    <Modal
      title="Подбор по складу"
      open
      width={1040}
      centered
      className="purchase-picker"
      onCancel={onClose}
      footer={null}
      styles={{ body: { maxHeight: "calc(100dvh - 135px)", overflow: "auto", paddingRight: 6 } }}
    >
      <div className="picker-filters">
        <label>
          Поиск
          <Input
            autoFocus
            allowClear
            aria-label="Поиск детали"
            prefix={<SearchOutlined />}
            value={q}
            maxLength={255}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            placeholder="Артикул, маркировка, MPN или название"
          />
        </label>
        <label>
          Категория
          <Select
            aria-label="Категория подбора"
            showSearch
            optionFilterProp="label"
            allowClear
            placeholder="Все категории"
            value={category}
            options={categories.data?.results
              .filter((c) => c.is_active)
              .map((c) => ({ value: c.id, label: c.name }))}
            onChange={(v) => {
              setCategory(v);
              changeParameter();
            }}
          />
        </label>
        <label>
          Корпус
          <Input
            allowClear
            aria-label="Корпус детали"
            value={housing}
            maxLength={80}
            onChange={(e) => {
              setHousing(e.target.value);
              setPage(1);
            }}
            placeholder="Например, 0805"
          />
        </label>
        <label>
          Характеристика
          <Select
            aria-label="Характеристика"
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="Все характеристики"
            value={code}
            options={definitions.data
              ?.filter(
                (d) =>
                  !template.length ||
                  template.includes(d.code) ||
                  d.category_id === category ||
                  !d.code.startsWith("sc_"),
              )
              .map((d) => ({ label: d.name, value: d.code }))}
            onChange={changeParameter}
          />
        </label>
        <label>
          Значение
          <Space.Compact block>
            {definition?.kind === "boolean" || definition?.kind === "enum" ? (
              <Select
                aria-label="Значение параметра"
                allowClear
                placeholder="Любое"
                value={value || undefined}
                options={
                  definition.kind === "boolean"
                    ? [
                        { label: "Да", value: "true" },
                        { label: "Нет", value: "false" },
                      ]
                    : definition.options.map((v) => ({ label: v, value: v }))
                }
                onChange={(v) => {
                  setPage(1);
                  setValue(v ?? "");
                }}
              />
            ) : (
              <Input
                aria-label="Значение параметра"
                allowClear
                disabled={!code}
                placeholder={numeric ? "Число" : "Любое"}
                value={value}
                status={invalid ? "error" : undefined}
                onChange={(e) => {
                  setValue(e.target.value);
                  setPage(1);
                }}
              />
            )}
            {definition?.unit && (
              <Select
                aria-label="Единица параметра"
                style={{ minWidth: 80, maxWidth: 105 }}
                value={unit ?? definition.unit}
                options={definition.compatible_units.map((u) => ({ label: u, value: u }))}
                onChange={(v) => {
                  setPage(1);
                  setUnit(v);
                }}
              />
            )}
          </Space.Compact>
        </label>
        <Button onClick={reset}>Сбросить фильтры</Button>
      </div>
      <div className="picker-status">
        {supplier ? (
          <Checkbox
            checked={allVendors}
            onChange={(e) => {
              setAllVendors(e.target.checked);
              setPage(1);
            }}
          >
            Искать по артикулам всех поставщиков
          </Checkbox>
        ) : (
          <Typography.Text type="secondary">Артикулы всех поставщиков</Typography.Text>
        )}
        {!!list.data && (
          <Pagination
            size="small"
            pageSize={3}
            current={page}
            total={list.data.count}
            onChange={setPage}
            showSizeChanger={false}
            showTotal={(n) => "Найдено " + n}
          />
        )}
      </div>
      {invalid ? (
        <Alert type="warning" message="Введите число для сравнения" />
      ) : list.isError ? (
        <Alert type="error" message={getApiErrorDetail(list.error)} />
      ) : list.isFetching ? (
        <Spin />
      ) : !rows.length ? (
        <Empty description="Подходящих деталей нет. Измените условия поиска." />
      ) : (
        <div className="picker-results">
          {rows.map((row, index) => {
            const { part, stock } = row;
            const codes = supplierCodes(row, activeSupplier);
            return (
              <article className="picker-card" key={part.id}>
                <div className="picker-ident">
                  <Typography.Text type="secondary">{part.article}</Typography.Text>
                  <h4>{part.name}</h4>
                </div>
                <div className="picker-balance">
                  <strong>{stockText(row)}</strong>
                  {stock?.locations.length
                    ? stock.locations.map((loc, i) => (
                        <div key={i} className="picker-address">
                          <span>
                            {loc.warehouse} / {addressText(loc)}
                          </span>
                          <b>
                            {qty(loc.available)} из {qty(loc.quantity)}
                          </b>
                        </div>
                      ))
                    : stock && <div>Нет остатков по ячейкам</div>}
                </div>
                <Button
                  type="primary"
                  block
                  aria-label={"Выбрать " + part.article}
                  onClick={() => onChoose(part)}
                >
                  Выбрать
                </Button>
                <div className="picker-vendor">{codes || "Нет артикула поставщика"}</div>
                <dl>
                  {[
                    ["Маркировка", row.markings.join(", ")],
                    ["Производитель", part.manufacturer_name],
                    ["MPN", part.mpn],
                    ["Корпус", part.package],
                  ].map(([label, text]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{text || "—"}</dd>
                    </div>
                  ))}
                  {comparison.map((param) => (
                    <div key={param.key} className={param.different ? "picker-different" : ""}>
                      <dt>{param.name}</dt>
                      <dd>{param.values[index]}</dd>
                    </div>
                  ))}
                </dl>
              </article>
            );
          })}
        </div>
      )}
    </Modal>
  );
}

export function VendorLink({
  part,
  supplier,
  title,
}: {
  part: number;
  supplier: number;
  title: string;
}) {
  const detail = useComponent(part, false);
  const vendor = usePurchaseSupplier(supplier);
  const link = useLinkVendorCode(part, supplier);
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState("");
  const codes = detail.data?.vendor_codes.filter((c) => c.supplier_id === supplier) ?? [];
  async function submit() {
    if (!code.trim() || link.isPending) return;
    try {
      await link.mutateAsync(code.trim());
      notification.success({ message: "Артикул привязан к позиции" });
      setOpen(false);
      setCode("");
    } catch {
      /* Ошибка показана рядом с полем. */
    }
  }
  return (
    <div className="purchase-vendor">
      <strong>{vendor.data?.name ?? "Поставщик"}</strong>
      {codes.map((entry) => (
        <Tag key={entry.vendor_sku}>{entry.vendor_sku}</Tag>
      ))}
      <RoleGate permission={PERM_CHANGE_PART}>
        <Button
          size="small"
          type="link"
          disabled={!vendor.data}
          onClick={() => {
            link.reset();
            setOpen(true);
          }}
        >
          Привязать артикул
        </Button>
        {open && (
          <Modal
            open
            title="Привязать артикул поставщика"
            onCancel={() => setOpen(false)}
            okText="Привязать"
            cancelText="Отмена"
            onOk={submit}
            confirmLoading={link.isPending}
            okButtonProps={{ disabled: !code.trim() }}
          >
            <Typography.Paragraph>{title}</Typography.Paragraph>
            <label>
              {vendor.data?.name}
              <Input
                autoFocus
                aria-label="Новый артикул поставщика"
                value={code}
                maxLength={128}
                placeholder="Артикул из накладной"
                onChange={(e) => {
                  setCode(e.target.value);
                  link.reset();
                }}
                onPressEnter={submit}
              />
            </label>
            <Typography.Paragraph type="secondary">
              Код сразу сохранится в карточке. Остальные артикулы и цены не изменятся.
            </Typography.Paragraph>
            {link.error && <Alert type="error" message={getApiErrorDetail(link.error)} />}
          </Modal>
        )}
      </RoleGate>
      {(vendor.isError || detail.isError) && (
        <Typography.Text type="danger">Не удалось загрузить данные поставщика</Typography.Text>
      )}
    </div>
  );
}
