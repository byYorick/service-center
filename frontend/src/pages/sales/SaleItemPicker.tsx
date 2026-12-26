import { Button, Card, Flex, Form, Input, Radio, Typography, type InputRef } from "antd";
import { useRef, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useAddSaleItem } from "@/api/hooks/useSales";
import { useScanLookup } from "@/api/hooks/useScan";
import { useWarehouses } from "@/api/hooks/useWarehouses";
import { useAuth } from "@/auth/useAuth";
import { PERM_ADD_STOCK_MOVEMENT } from "@/shared/permissions";
import type { Sale } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { notification } from "@/shared/feedback";
import { isPositiveQuantity, normalizeDecimal } from "./saleQuantity";

type Values = { part: number; quantity: string; price?: string };

export function SaleItemPicker({ sale }: { sale: Sale }) {
  const { hasPermission } = useAuth();
  const canPreview = hasPermission(PERM_ADD_STOCK_MOVEMENT);
  const [form] = Form.useForm<Values>();
  const input = useRef<InputRef>(null);
  const [code, setCode] = useState("");
  const [manual, setManual] = useState(false);
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);
  const add = useAddSaleItem(sale.id);
  const lookup = useScanLookup();
  const scanning = useRef(false);
  const busy = lookup.isPending || add.isPending;
  const warehouses = useWarehouses({ kind: "service_main", is_active: true, page_size: 1 });
  const warehouse = warehouses.data?.results[0]?.id;
  const part = Form.useWatch("part", form);
  const quantity = normalizeDecimal(Form.useWatch("quantity", form) ?? "");
  const hasLines = sale.items.some((item) => item.part === part);

  async function scan() {
    const barcode = code.trim();
    if (!barcode || busy || scanning.current) return;
    scanning.current = true;
    try {
      const result = await lookup.mutateAsync(barcode);
      if (result.type !== "lot" || result.barcode !== barcode) {
        notification.error({ message: "Укажите полный штрихкод партии" });
        return;
      }
      await add.mutateAsync({ lot: result.id, quantity: "1" });
      notification.success({ message: "Добавлена партия " + barcode });
      setCode("");
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось добавить партию") });
    } finally {
      scanning.current = false;
      input.current?.focus({ cursor: "all" });
    }
  }

  async function submit(values: Values) {
    if (busy) return;
    if (manual && !allocations.length) {
      notification.error({ message: "Укажите количество по партиям" });
      return;
    }
    try {
      await add.mutateAsync({
        part: values.part,
        quantity: normalizeDecimal(values.quantity),
        price: normalizeDecimal(values.price ?? "") || undefined,
        allocations: manual
          ? allocations.map((row) => ({ lot: row.lot_id, quantity: row.quantity }))
          : undefined,
      });
      notification.success({ message: "Позиция добавлена" });
      form.resetFields();
      setAllocations([]);
      input.current?.focus();
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось добавить позицию") });
    }
  }

  return (
    <Card size="small" title="Подбор позиции">
      <Flex vertical gap="middle">
        <Input
          ref={input}
          data-scan-target
          autoFocus
          allowClear
          size="large"
          placeholder="Сканер / штрихкод партии — Enter добавляет сразу"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onPressEnter={() => void scan()}
          readOnly={busy}
        />
        <Radio.Group
          value={manual}
          disabled={busy}
          onChange={(e) => {
            setManual(e.target.value);
            setAllocations([]);
          }}
          optionType="button"
          buttonStyle="solid"
          options={[
            { value: false, label: "FIFO (номенклатура)" },
            { value: true, label: "Партия вручную" },
          ]}
        />
        <Form
          form={form}
          layout="vertical"
          disabled={busy}
          initialValues={{ quantity: "1" }}
          onFinish={submit}
        >
          <Flex gap="small" wrap align="start">
            <Form.Item
              name="part"
              label="Номенклатура"
              rules={[{ required: true, message: "Выберите номенклатуру" }]}
            >
              <EntitySelect entity="part" placeholder="Номенклатура" />
            </Form.Item>
            <Form.Item
              name="quantity"
              label="Количество"
              rules={[
                {
                  validator: (_, value: string) =>
                    isPositiveQuantity(normalizeDecimal(value ?? ""))
                      ? Promise.resolve()
                      : Promise.reject(
                          new Error("Укажите количество больше нуля, до трёх знаков после запятой"),
                        ),
                },
              ]}
            >
              <Input placeholder="Кол-во" inputMode="decimal" />
            </Form.Item>
            <Form.Item
              name="price"
              label="Цена за единицу"
              rules={[
                {
                  pattern: /^\d{1,10}([.,]\d{1,2})?$/,
                  message: "Введите цену с точностью до копеек",
                },
              ]}
            >
              <Input placeholder="Из партии" inputMode="decimal" />
            </Form.Item>
          </Flex>
          {manual && part && warehouse ? (
            <LotPicker
              key={part}
              partId={part}
              warehouseId={warehouse}
              quantity={quantity}
              ownerId={null}
              fixedMode
              defaultMode="manual"
              onChange={setAllocations}
              disabled={busy}
            />
          ) : !manual && canPreview && part && warehouse && !hasLines ? (
            <LotPicker
              partId={part}
              warehouseId={warehouse}
              quantity={quantity}
              ownerId={null}
              fixedMode
              defaultMode="fifo"
            />
          ) : (
            <Typography.Paragraph type="secondary">
              {manual
                ? "Выберите номенклатуру и распределите количество по партиям."
                : "Сервер подберёт партии по FIFO с учётом уже добавленных позиций."}
            </Typography.Paragraph>
          )}
          <Button type="dashed" loading={add.isPending} htmlType="submit">
            Добавить
          </Button>
        </Form>
      </Flex>
    </Card>
  );
}
