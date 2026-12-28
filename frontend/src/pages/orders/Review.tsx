import { copyMessage } from "@/shared/copyMessage";
import { notification } from "@/shared/feedback";
import { useState } from "react";
import { Alert, Button, Checkbox, Form, Input, InputNumber, Modal, Select, Space, Tag } from "antd";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import { apiClient } from "@/api/client";
import { getApiErrorDetail } from "@/api/errors";
import { useReplayablePost } from "@/api/hooks/useReplayablePost";
import type { components } from "@/api/generated/schema";
import { keys } from "@/api/keys";

export function Timing({ value: t }: { value: components["schemas"]["Timing"] }) {
  if (!t?.limit && !t?.callback_due) return null;
  return (
    <div>
      {t.callback_due && <Tag color="blue">Перезвонить</Tag>}
      {t.limit ? (
        <Tag color={t.late ? "orange" : undefined}>
          {t.late ? "Задержка этапа" : "Этап"} · {t.hours}/{t.limit} кал. ч
        </Tag>
      ) : null}
      <div>{[t.owner, t.callback, t.action].filter(Boolean).join(" · ")}</div>
    </div>
  );
}
type Trace = {
  order: number;
  number: string;
  part: string;
  lot: number;
  owner: boolean;
  quantity: string;
  supplier: string | null;
  purchase: number | null;
};
type ReviewData = {
  next_action: string;
  callback_on: string | null;
  message: string;
  gaps: string[];
  plan: { name: string; quantity: string }[];
  rows: {
    part: string;
    lot: number;
    cell: string;
    owner: boolean;
    quantity: string;
    reserved: string;
    issued: string;
    used: string;
    returned: string;
    scrapped: string;
    released: string;
  }[];
  installed: Trace[];
  original: Trace[];
  removed: {
    id: number;
    name: string;
    quantity: number;
    fate: keyof typeof fates;
    basis: string;
  }[];
};
const fates = {
  return: "Вернуть клиенту",
  check: "Оставить на проверку",
  transfer: "Передать сервису по документу",
};
function History({ items }: { items: Trace[] }) {
  return (
    <>
      {items.map((r, i) => (
        <p key={i}>
          <Link to={"/orders/" + r.order}>№{r.number}</Link> · {r.part} × {r.quantity} · партия №
          {r.lot} · {r.owner ? "клиент" : "сервис"}{" "}
          {r.supplier && (
            <>
              {" "}
              · {r.supplier} · закупка №{r.purchase}
            </>
          )}
        </p>
      ))}
    </>
  );
}

export function Review({
  id,
  closed,
  navigate,
}: {
  id: number;
  closed: boolean;
  navigate: (key: string) => void;
}) {
  const [page, set] = useState<"follow" | "removed">();
  const [only, filter] = useState(false);
  const base = "/orders/" + id + "/";
  const client = useQueryClient();
  const post = useReplayablePost();
  const { hasPermission } = useAuth();
  const q = useQuery({
    queryKey: keys.orders.review(id),
    enabled: !!page,
    staleTime: 0,
    queryFn: async () => (await apiClient.get<ReviewData>(base + "reconciliation/")).data,
  });
  const [copying, setCopying] = useState(false);
  const d = q.data;
  const openRows = d?.rows.filter((r) => +r.reserved || +r.issued) ?? [];
  const [form] = Form.useForm();
  const save = useMutation({
    mutationFn: async (values: Record<string, unknown>) => {
      if (page === "follow")
        await apiClient.post(base + "follow/", {
          ...values,
          callback_on: values.callback_on || null,
        });
      else await post(base + "removed/", values);
    },
    onSuccess: async () => {
      form.resetFields();
      await client.invalidateQueries({ queryKey: keys.orders.all });
      if (page === "follow") set(undefined);
    },
  });
  function go(key: string) {
    set(undefined);
    navigate(key);
  }
  return (
    <Space wrap>
      <Button type="text" onClick={() => set("follow")}>
        Контакт и смета
      </Button>
      <Button type="text" onClick={() => set("removed")}>
        Сверка деталей
      </Button>
      {page && (
        <Modal
          open
          width={740}
          title={page === "follow" ? "Контакт и смета" : "Сверка перед выдачей"}
          footer={null}
          onCancel={() => {
            if (!save.isPending) {
              set(undefined);
              save.reset();
              filter(false);
            }
          }}
        >
          {q.isError ? (
            <Alert type="error" message="Не удалось загрузить заказ" />
          ) : !d || (q.isFetching && !copying) ? (
            "Загрузка…"
          ) : page === "follow" ? (
            <>
              <Form
                layout="vertical"
                disabled={closed || !hasPermission("orders.change_repairorder")}
                initialValues={d}
                onFinish={(v) => save.mutate(v)}
              >
                <Form.Item name="callback_on" label="Перезвонить">
                  <Input type="date" />
                </Form.Item>
                <Form.Item name="next_action" label="Следующее действие">
                  <Input maxLength={180} />
                </Form.Item>
                <Button htmlType="submit" loading={save.isPending}>
                  Сохранить контакт
                </Button>
              </Form>
              <h4>Текст для клиента</h4>
              {d.message ? (
                <>
                  <Input.TextArea
                    readOnly
                    autoSize
                    value={d.message}
                    onFocus={(e) => e.target.select()}
                  />
                  <Button
                    loading={copying}
                    onClick={async () => {
                      setCopying(true);
                      try {
                        const latest = await q.refetch();
                        if (latest.isSuccess && latest.data.message === d.message)
                          await copyMessage(d.message);
                        else notification.warning({ message: "Смету нужно сверить заново" });
                      } finally {
                        setCopying(false);
                      }
                    }}
                  >
                    Скопировать
                  </Button>
                </>
              ) : (
                <Button onClick={() => go("approvals")}>К согласованию сметы</Button>
              )}
            </>
          ) : (
            <>
              <Space wrap>
                <Checkbox checked={only} onChange={(e) => filter(e.target.checked)}>
                  Только расхождения
                </Checkbox>
                <Button onClick={() => go("stock")}>Склад и резервы</Button>
                <Button onClick={() => go("work")}>Работы и детали</Button>
              </Space>
              {d.rows.length > 0 && (
                <Alert
                  type={openRows.length ? "warning" : "success"}
                  message={
                    openRows.length
                      ? "Незакрытые строки склада · " + openRows.length
                      : "Склад сверён. Необъяснённый остаток равен нулю."
                  }
                />
              )}
              {d.gaps.map((g, i) => (
                <Alert key={i} type="warning" message={g} />
              ))}
              {!only && (
                <>
                  <h4>План</h4>
                  {d.plan.map((x) => x.name + " × " + x.quantity).join(", ") || "—"}
                </>
              )}
              {only && !d.gaps.length && !d.rows.some((r) => +r.reserved || +r.issued) && (
                <Alert type="success" message="Расхождений нет" />
              )}
              {d.rows
                .filter((r) => !only || +r.issued || +r.reserved)
                .map((r, i) => (
                  <p key={i}>
                    <strong>
                      {r.part} · №{r.lot} · {r.cell} · {r.owner ? "клиент" : "сервис"}
                    </strong>
                    <br />
                    Всего {+r.quantity} · резерв {+r.reserved} · у мастера {+r.issued} ·
                    использовано {+r.used} · возвращено {+r.returned} · брак {+r.scrapped} · снято с
                    резерва {+r.released}
                  </p>
                ))}
              {!only && (
                <>
                  <h4>Установлено</h4>
                  <History items={d.installed} />
                  {d.original.length > 0 && (
                    <>
                      <h4>Исходный ремонт по гарантии</h4>
                      <History items={d.original} />
                    </>
                  )}
                  <h4>Снятые детали</h4>
                  {d.removed.map((r) => (
                    <p key={r.id}>
                      {r.name} × {r.quantity} · {fates[r.fate]} {r.basis}
                    </p>
                  ))}
                  {!closed && hasPermission("orders.add_orderpart") && (
                    <Form
                      form={form}
                      layout="vertical"
                      initialValues={{ quantity: 1, fate: "return" }}
                      onFinish={(v) => save.mutate(v)}
                    >
                      <Form.Item
                        name="name"
                        label="Снятая деталь"
                        rules={[{ required: true, whitespace: true }]}
                      >
                        <Input maxLength={180} />
                      </Form.Item>
                      <Form.Item name="quantity" label="Штук">
                        <InputNumber min={1} precision={0} />
                      </Form.Item>
                      <Form.Item name="fate" label="Согласовано с клиентом">
                        <Select
                          options={Object.entries(fates).map(([value, label]) => ({
                            value,
                            label,
                          }))}
                        />
                      </Form.Item>
                      <Form.Item name="basis" label="Документ (обязателен для передачи сервису)">
                        <Input maxLength={180} />
                      </Form.Item>
                      <p>Запись попадёт в акт. Владелец и остатки на складе сохранятся.</p>
                      <Button htmlType="submit" loading={save.isPending}>
                        Записать в акт
                      </Button>
                    </Form>
                  )}
                </>
              )}
            </>
          )}
          {save.isError && (
            <Alert type="error" message={getApiErrorDetail(save.error, "Ошибка записи")} />
          )}
        </Modal>
      )}
    </Space>
  );
}
