import Decimal from "decimal.js";
import { Button, Form, Input, Select, Typography } from "antd";
import { useState, type Dispatch, type SetStateAction } from "react";
import type { Part, PurchaseItemWrite } from "@/api/types";
import { EntitySelect, type EntityOption } from "@/components/EntitySelect";
import { LOT_CONDITION_LABELS, LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

import {
  EditOutlined,
  PlusOutlined,
  DeleteOutlined,
  CheckOutlined,
  CloseOutlined,
} from "@ant-design/icons";
import { RoleGate } from "@/components/RoleGate";
import { PERM_ADD_PART } from "@/shared/permissions";
import { CreatePartDialog } from "../parts/PartForm";
import { PurchasePicker, QuickPartSelect, VendorLink } from "./PurchasePicker";
import { PurchaseCalculator } from "./PurchaseCalculator";
import { purchaseEstimate, packLabel } from "./purchaseForms";
import "./PurchaseDraft.css";

type LinesProps = {
  supplierId?: number;
  items: PurchaseItemWrite[];
  setItems: Dispatch<SetStateAction<PurchaseItemWrite[]>>;
  initialUnits?: Record<number, string>;
  pending: boolean;
  initialLabels?: Record<number, string>;
  initialOrders?: Record<number, string>;
  showCost: boolean;
  onPending: (pending: boolean) => void;
};

const normalize = (value: string) => value.trim().replace(",", ".");
const moneyRule = { pattern: /^\d{1,10}(?:\.\d{1,2})?$/, message: "До 2 знаков после запятой" };
const quantityRule = {
  pattern: /^(?!0+(?:\.0+)?$)\d{1,9}(?:\.\d{1,3})?$/,
  message: "Больше 0, до 3 знаков после запятой",
};

export function PurchaseDraftLines({
  supplierId,
  items,
  setItems,
  initialUnits = {},
  pending,
  initialLabels = {},
  initialOrders = {},
  showCost,
  onPending,
}: LinesProps) {
  const [form] = Form.useForm<PurchaseItemWrite>();
  const [units, setUnits] = useState<Record<number, string>>({});
  const [packSize, setPackSize] = useState<string | null>(null);
  const [calculating, setCalculating] = useState(false);
  const unitOf = (id: number) => units[id] || initialUnits[id] || "";
  const quantity = Form.useWatch("quantity", form);
  const [partLabels, setPartLabels] = useState<Record<number, string>>({});
  const [orderLabels, setOrderLabels] = useState<Record<number, string>>({});
  const [editing, setEditing] = useState<number | null>(null);
  const [search, setSearch] = useState<string>();
  const [creating, setCreating] = useState(false);
  const [markup, setMarkup] = useState("50");
  const [manual, setManual] = useState(false);
  const markupValid = /^\d{1,5}(?:\.\d{1,2})?$/.test(markup);
  function recalculate(cost: string, percent: string) {
    const price =
      moneyRule.pattern.test(cost) &&
      /^\d{1,5}(?:\.\d{1,2})?$/.test(percent) &&
      new Decimal(cost).gt(0)
        ? new Decimal(cost)
            .times(new Decimal(percent).plus(100))
            .div(100)
            .toFixed(2, Decimal.ROUND_HALF_UP)
        : "";
    form.setFieldValue("sale_price", price);
  }
  const partId = Form.useWatch("part", form);
  const orderId = Form.useWatch("reserved_for_order", form);
  const labelOf = (id: number) => partLabels[id] || initialLabels[id] || `#${id}`;
  const orderOf = (id: number) => orderLabels[id] || initialOrders[id] || `#${id}`;
  const option = (id: number | null | undefined, label: (id: number) => string): EntityOption[] =>
    id == null ? [] : [{ value: id, label: label(id) }];
  const reset = () => {
    setEditing(null);
    setPackSize(null);
    setManual(false);
    setMarkup("50");
    form.resetFields();
    onPending(false);
  };
  const save = (values: PurchaseItemWrite) => {
    if (showCost && !manual && !markupValid) return;
    const line = {
      ...values,
      pack_size: packSize,
      unit_cost: showCost ? values.unit_cost : editing === null ? "0" : items[editing].unit_cost,
      sale_price: values.sale_price || null,
      reserved_for_order: values.reserved_for_order ?? null,
      placements:
        editing !== null && items[editing].part === values.part ? items[editing].placements : [],
    };
    setItems((prev) =>
      editing === null ? [...prev, line] : prev.map((item, i) => (i === editing ? line : item)),
    );
    reset();
  };
  const rememberPart = (part: Part) => {
    if (partId !== part.id) setPackSize(null);
    setUnits((prev) => ({ ...prev, [part.id]: part.unit }));
    setPartLabels((prev) => ({ ...prev, [part.id]: part.article + " — " + part.name }));
  };
  const choosePart = (part: Part) => {
    if (!part.is_active) return;
    rememberPart(part);
    form.setFieldValue("part", part.id);
    onPending(true);
    setSearch(undefined);
  };
  const editor = (key: string | number) => (
    <tr key={key} className="purchase-entry">
      <td data-label="Номенклатура">
        <Form.Item name="part" rules={[{ required: true, message: "Выберите позицию" }]}>
          <QuickPartSelect
            supplier={supplierId}
            selectedLabel={partId ? labelOf(partId) : undefined}
            onPick={rememberPart}
            onCompare={setSearch}
          />
        </Form.Item>
      </td>
      <td data-label="Состояние">
        <Form.Item name="condition" rules={[{ required: true }]}>
          <Select aria-label="Состояние" options={LOT_CONDITION_OPTIONS} />
        </Form.Item>
      </td>
      <td data-label="Кол-во">
        <Form.Item
          name="quantity"
          normalize={normalize}
          rules={[{ required: true, message: "Укажите количество" }, quantityRule]}
        >
          <Input inputMode="decimal" aria-label="Кол-во" placeholder="Кол-во" />
        </Form.Item>
        {partId && (
          <span className="purchase-pack-note">
            {packSize && quantity ? packLabel(quantity, packSize, unitOf(partId)) : unitOf(partId)}
          </span>
        )}
      </td>
      {showCost && (
        <td data-label="Себестоимость">
          <Form.Item
            name="unit_cost"
            normalize={normalize}
            rules={[{ required: true, message: "Укажите стоимость" }, moneyRule]}
          >
            <Input
              inputMode="decimal"
              aria-label="Себестоимость"
              placeholder="Себест."
              suffix="₽"
            />
          </Form.Item>
        </td>
      )}
      <td data-label="Цена продажи">
        <Form.Item name="sale_price" normalize={normalize} rules={[moneyRule]}>
          <Input
            inputMode="decimal"
            aria-label="Цена продажи"
            placeholder="По каталогу"
            suffix="₽"
          />
        </Form.Item>
      </td>
      <td data-label="Заказ-наряд">
        <Form.Item name="reserved_for_order">
          <EntitySelect
            entity="order"
            ariaLabel="Заказ-наряд"
            placeholder="Без заказа"
            params={{ status_group: "open" }}
            extraOptions={option(orderId, orderOf)}
            onChange={(id, entry) => {
              if (id != null && entry) setOrderLabels((prev) => ({ ...prev, [id]: entry.label }));
            }}
          />
        </Form.Item>
      </td>
      <td className="purchase-actions">
        {editing === null ? (
          <Button htmlType="submit" type="primary">
            Добавить
          </Button>
        ) : (
          <>
            <Button
              aria-label="Применить изменения"
              title="Применить изменения"
              type="primary"
              htmlType="submit"
              icon={<CheckOutlined />}
            />
            <Button
              aria-label="Отменить изменения"
              title="Отменить изменения"
              onClick={reset}
              icon={<CloseOutlined />}
            />
          </>
        )}
      </td>
    </tr>
  );
  return (
    <section className="purchase-lines" aria-label="Позиции закупки">
      <div className="purchase-lines-title">
        <Typography.Text strong>Позиции закупки · {items.length}</Typography.Text>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Button disabled={!partId} onClick={() => setCalculating(true)}>
            Расчёт по накладной
          </Button>
          <Button onClick={() => setSearch("")}>Подбор по складу</Button>
          <RoleGate permission={PERM_ADD_PART}>
            <Button
              aria-label="Новая номенклатура"
              icon={<PlusOutlined />}
              onClick={() => setCreating(true)}
            >
              Новая номенклатура
            </Button>
          </RoleGate>
        </div>
      </div>
      {showCost && (
        <div className="purchase-markup">
          <label htmlFor="line-markup">Наценка</label>
          <Input
            aria-label="Наценка"
            id="line-markup"
            suffix="%"
            inputMode="decimal"
            style={{ width: 108 }}
            status={!manual && !markupValid ? "error" : undefined}
            value={markup}
            onChange={(e) => {
              const next = normalize(e.target.value);
              setManual(false);
              setMarkup(next);
              recalculate(form.getFieldValue("unit_cost"), next);
            }}
          />
          {manual ? (
            <>
              <Typography.Text>Цена задана вручную</Typography.Text>
              <Button
                size="small"
                onClick={() => {
                  setManual(false);
                  recalculate(form.getFieldValue("unit_cost"), markup);
                }}
              >
                Рассчитать по наценке
              </Button>
            </>
          ) : (
            <Typography.Text type={markupValid ? "secondary" : "danger"}>
              {markupValid
                ? "От себестоимости за единицу. Цену можно изменить вручную."
                : "Введите процент с точностью до сотых"}
            </Typography.Text>
          )}
        </div>
      )}
      <Form
        name="purchase-line"
        form={form}
        layout="inline"
        initialValues={{ condition: "new", quantity: "1", unit_cost: "0" }}
        onValuesChange={(changed, values) => {
          if ("quantity" in changed) setPackSize(null);
          if ("sale_price" in changed) setManual(true);
          if (showCost && !manual && "unit_cost" in changed) recalculate(values.unit_cost, markup);
          onPending(
            editing !== null ||
              values.part != null ||
              values.quantity !== "1" ||
              (showCost && values.unit_cost !== "0") ||
              !!values.sale_price ||
              values.condition !== "new" ||
              !!values.reserved_for_order,
          );
        }}
        onFinish={save}
      >
        <table aria-label="Состав закупки">
          <colgroup>
            <col />
            <col style={{ width: "12%" }} />
            <col style={{ width: "9%" }} />
            {showCost && <col style={{ width: "15%" }} />}
            <col style={{ width: "15%" }} />
            <col style={{ width: "16%" }} />
            <col style={{ width: 122 }} />
          </colgroup>
          <thead>
            <tr>
              <th>Номенклатура</th>
              <th>Состояние</th>
              <th>Кол-во</th>
              {showCost && <th>Себестоимость</th>}
              <th>Цена продажи</th>
              <th>Заказ-наряд</th>
              <th aria-label="Действия" />
            </tr>
          </thead>
          <tbody>
            {items.map((row, index) =>
              editing === index ? (
                editor(index)
              ) : (
                <tr key={index}>
                  <td data-label="Номенклатура">{labelOf(row.part)}</td>
                  <td data-label="Состояние">{LOT_CONDITION_LABELS[row.condition]}</td>
                  <td data-label="Кол-во">
                    <span>{formatQuantity(row.quantity).replace(".", ",")}</span> {unitOf(row.part)}
                    {row.pack_size && (
                      <span className="purchase-pack-note">
                        {packLabel(row.quantity, row.pack_size, unitOf(row.part))}
                      </span>
                    )}
                  </td>
                  {showCost && <td data-label="Себестоимость">{formatMoney(row.unit_cost)}</td>}
                  <td data-label="Цена продажи">
                    {row.sale_price ? formatMoney(row.sale_price) : "По каталогу"}
                  </td>
                  <td data-label="Заказ-наряд">
                    {row.reserved_for_order == null ? "—" : orderOf(row.reserved_for_order)}
                  </td>
                  <td className="purchase-actions">
                    <Button
                      aria-label="Изменить"
                      title="Изменить"
                      type="text"
                      disabled={pending || editing !== null || partId != null}
                      icon={<EditOutlined />}
                      onClick={() => {
                        setEditing(index);
                        setPackSize(row.pack_size ?? null);
                        setManual(true);
                        form.setFieldsValue(row);
                        onPending(true);
                      }}
                    />
                    <Button
                      aria-label="Удалить"
                      title="Удалить"
                      danger
                      type="text"
                      disabled={editing !== null}
                      icon={<DeleteOutlined />}
                      onClick={() => setItems((prev) => prev.filter((_, i) => i !== index))}
                    />
                  </td>
                </tr>
              ),
            )}
            {editing === null && editor("add")}
          </tbody>
        </table>
      </Form>
      {pending && (
        <div role="status" className="purchase-pending">
          {editing === null
            ? "Строка ещё не добавлена. Добавьте её или очистите поля."
            : "Изменения строки ещё не применены."}
          {editing === null && (
            <Button size="small" onClick={reset}>
              Очистить строку
            </Button>
          )}
        </div>
      )}
      {calculating && partId && (
        <PurchaseCalculator
          unit={unitOf(partId)}
          showCost={showCost}
          initial={{
            quantity: form.getFieldValue("quantity"),
            unit_cost: form.getFieldValue("unit_cost"),
            pack_size: packSize,
          }}
          onClose={() => setCalculating(false)}
          onApply={({ quantity, unit_cost, pack_size }) => {
            setPackSize(pack_size ?? null);
            form.setFieldsValue({ quantity, unit_cost });
            if (showCost && !manual) recalculate(unit_cost, markup);
            onPending(true);
            setCalculating(false);
          }}
        />
      )}
      {partId && supplierId ? (
        <VendorLink
          key={partId + "-" + supplierId}
          part={partId}
          supplier={supplierId}
          title={labelOf(partId)}
        />
      ) : null}
      {search !== undefined && (
        <PurchasePicker
          initialSearch={search}
          supplier={supplierId}
          onClose={() => setSearch(undefined)}
          onChoose={choosePart}
        />
      )}
      {items.length > 0 && showCost && (
        <div className="purchase-estimate">
          Предварительная сумма <strong>{formatMoney(purchaseEstimate(items))}</strong>
        </div>
      )}
      {creating && (
        <CreatePartDialog
          supplierId={supplierId}
          onClose={() => setCreating(false)}
          onCreated={choosePart}
        />
      )}
    </section>
  );
}
