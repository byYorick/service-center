import { Alert, Button, Checkbox, Form, Input, Modal, Space } from "antd";
import { useState } from "react";
import type { Purchase, PurchaseUpdate } from "@/api/types";
import { getApiErrorDetail } from "@/api/errors";
import { formatMoney as money } from "@/shared/money";
import { notification } from "@/shared/feedback";
export function Charges({
  data: c,
  save,
  busy,
}: {
  data: NonNullable<Purchase["charges"]>;
  save?: (input: PurchaseUpdate) => Promise<Purchase>;
  busy: boolean;
}) {
  const [open, set] = useState(false);
  return (
    <div>
      <Space wrap>
        <details>
          <summary style={{ cursor: "pointer" }}>
            Скидка {money(c.discount)} · доставка {money(c.freight)} · расчёт себестоимости
          </summary>
          <p>
            Товары {money(c.goods)} · поставщику {money(c.supplier)} · отдельно перевозчику{" "}
            {money(c.carrier_cost)} · в себестоимость {money(c.supplier)} · изменение кассы{" "}
            {c.cash === null ? "заблокировано" : "−" + money(c.cash)}
          </p>
          {c.lines.map((l) => (
            <div key={l.id}>
              {l.article} · {money(l.goods)} − {money(l.discount)} + {money(l.freight)} ={" "}
              {money(l.amount)} · за единицу {money(l.unit)}{" "}
              {Number(l.difference) !== 0 && " · расхождение " + l.difference + " ₽"}
            </div>
          ))}
        </details>
        {save && (
          <Button disabled={busy} onClick={() => set(true)}>
            Скидка и доставка
          </Button>
        )}
      </Space>
      {c.errors.map((e, i) => (
        <Alert type="warning" key={i} message={e} />
      ))}
      {open && (
        <Modal title="Скидка и доставка" open footer={null} onCancel={() => set(false)}>
          <Form
            layout="vertical"
            initialValues={c}
            onFinish={async (charges) => {
              try {
                await save?.({ charges });
                set(false);
              } catch (e) {
                notification.error({ message: getApiErrorDetail(e) });
              }
            }}
          >
            {Object.entries({
              discount: "Скидка на документ, ₽",
              freight: "Доставка в счёте поставщика, ₽",
              carrier_cost: "Отдельно перевозчику, ₽",
            }).map(([name, label]) => (
              <Form.Item
                key={name}
                name={name}
                label={label}
                normalize={(v) => v.replace(",", ".")}
                rules={[
                  {
                    required: true,
                    pattern: /^\d+(\.\d{1,2})?$/,
                    message: "Введите сумму до копеек",
                  },
                ]}
              >
                <Input inputMode="decimal" />
              </Form.Item>
            ))}
            <Form.Item name="payment_review" valuePropName="checked">
              <Checkbox>Есть аванс или нужна сверка оплаты</Checkbox>
            </Form.Item>
            <p>
              Доставка в счёте распределяется по стоимости после скидки. Отдельный платёж или аванс
              блокирует проведение. Сверьте кассу до изменения данных. При проведении вся сумма
              поставщику спишется один раз.
            </p>
            <Button type="primary" htmlType="submit" loading={busy}>
              Сохранить и пересчитать
            </Button>
          </Form>
        </Modal>
      )}
    </div>
  );
}
