import { Alert, Form, Input, Modal, Radio, Select } from "antd";
import Decimal from "decimal.js";
import { useState } from "react";
import type { PurchaseItemWrite } from "@/api/types";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

type Calculation = Pick<PurchaseItemWrite, "quantity" | "pack_size" | "unit_cost">;
type Basis = "unit" | "pack" | "total";
type Props = {
  initial: Calculation;
  unit: string;
  showCost: boolean;
  onClose: () => void;
  onApply: (value: Calculation) => void;
};

const amount = /^(?!0+(?:\.0+)?$)\d{1,9}(?:\.\d{1,3})?$/;
const money = /^\d{1,10}(?:\.\d{1,2})?$/;
const normalize = (text: string) => text.trim().replace(",", ".");
export function PurchaseCalculator({ initial, unit, showCost, onClose, onApply }: Props) {
  const [packed, setPacked] = useState(Boolean(initial.pack_size));
  const [size, setSize] = useState(initial.pack_size ? formatQuantity(initial.pack_size) : "");
  const [count, setCount] = useState(
    initial.pack_size ? new Decimal(initial.quantity).div(initial.pack_size).toFixed() : "1",
  );
  const [single, setSingle] = useState(initial.quantity ?? "1");
  const [basis, setBasis] = useState<Basis>("unit");
  const [prices, setPrices] = useState({ unit: initial.unit_cost || "0", pack: "", total: "" });
  const price = prices[basis];
  const qty = packed
    ? /^[1-9]\d{0,8}$/.test(count) && amount.test(size)
      ? new Decimal(count).times(size)
      : null
    : amount.test(single)
      ? new Decimal(single)
      : null;
  const input = money.test(price) ? new Decimal(price) : null;
  const total =
    qty && input
      ? basis === "unit"
        ? qty.times(input)
        : basis === "pack"
          ? input.times(count)
          : input
      : null;
  const cost = qty && total ? total.div(qty).toDecimalPlaces(2, Decimal.ROUND_HALF_UP) : null;
  const validQuantity = qty && qty.lt("1000000000");
  const validPrice =
    cost && cost.lt("10000000000") && total && total.toDecimalPlaces(2).lt("10000000000");
  const diff =
    cost &&
    qty &&
    total &&
    !qty
      .times(cost)
      .toDecimalPlaces(2, Decimal.ROUND_HALF_UP)
      .eq(total.toDecimalPlaces(2, Decimal.ROUND_HALF_UP));
  const valid = validQuantity && (!showCost || (validPrice && !diff));
  return (
    <Modal
      open
      title="Расчёт по накладной"
      onCancel={onClose}
      okText="Перенести в строку"
      cancelText="Отмена"
      okButtonProps={{ disabled: !valid }}
      onOk={() => {
        if (valid && qty && cost)
          onApply({
            quantity: qty.toFixed(),
            pack_size: packed ? size : null,
            unit_cost: cost.toFixed(2),
          });
      }}
    >
      <Form layout="vertical" component={false}>
        <Form.Item label="Количество">
          <Radio.Group
            value={packed}
            onChange={(e) => {
              setPacked(e.target.value);
              if (basis === "pack") setBasis("unit");
            }}
          >
            <Radio.Button value={false}>По единицам</Radio.Button>
            <Radio.Button value={true}>Упаковками</Radio.Button>
          </Radio.Group>
        </Form.Item>
        {packed ? (
          <div className="purchase-pack-grid">
            <Form.Item label="Упаковок" htmlFor="pack-count">
              <Input
                id="pack-count"
                inputMode="numeric"
                value={count}
                onChange={(e) => setCount(e.target.value.trim())}
              />
            </Form.Item>
            <Form.Item label="В упаковке" htmlFor="pack-size">
              <Input
                id="pack-size"
                inputMode="decimal"
                suffix={unit}
                value={size}
                onChange={(e) => setSize(normalize(e.target.value))}
              />
            </Form.Item>
          </div>
        ) : (
          <Form.Item label="Всего единиц" htmlFor="single-count">
            <Input
              id="single-count"
              inputMode="decimal"
              suffix={unit}
              value={single}
              onChange={(e) => setSingle(normalize(e.target.value))}
            />
          </Form.Item>
        )}
        {showCost && (
          <div className="purchase-pack-grid">
            <Form.Item label="Цена по накладной" htmlFor="cost-basis">
              <Select
                id="cost-basis"
                value={basis}
                onChange={setBasis}
                options={[
                  { label: "За единицу", value: "unit" },
                  ...(packed ? [{ label: "За упаковку", value: "pack" }] : []),
                  { label: "За всю строку", value: "total" },
                ]}
              />
            </Form.Item>
            <Form.Item label="Сумма по накладной" htmlFor="source-price">
              <Input
                id="source-price"
                suffix="₽"
                value={price}
                inputMode="decimal"
                onChange={(e) => setPrices({ ...prices, [basis]: normalize(e.target.value) })}
              />
            </Form.Item>
          </div>
        )}
        {!validQuantity ? (
          <Alert
            type="info"
            message={
              packed
                ? "Введите целое число упаковок и количество в каждой."
                : "Укажите положительное количество, до трёх знаков после запятой."
            }
          />
        ) : showCost && !validPrice ? (
          <Alert
            type="info"
            message="Укажите цену в рублях и копейках. В сумме допускается до 10 цифр до запятой."
          />
        ) : showCost && diff ? (
          <Alert
            type="warning"
            message="Сумма не делится на количество с точностью до копейки."
            description="Проверьте цену или разбейте позицию на строки с разной ценой за единицу. Сумма не будет изменена автоматически."
          />
        ) : (
          <Alert
            type="success"
            message={"На склад поступит " + qty.toFixed().replace(".", ",") + " " + unit}
            description={
              showCost && cost && total
                ? "За единицу " +
                  formatMoney(cost.toFixed(2)) +
                  " · За строку " +
                  formatMoney(total.toFixed(2))
                : undefined
            }
          />
        )}
      </Form>
    </Modal>
  );
}
