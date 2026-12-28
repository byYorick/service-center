import { Table } from "@/components/AdaptiveTable";
import "./RepairKitsDialog.css";
import { Alert, Button, Form, Input, InputNumber, Modal, Select, Space, Tag } from "antd";
import Decimal from "decimal.js";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  useApplyKit,
  useKitAvailability,
  usePublishKit,
  useRepairKits,
  type KitWrite,
  type RepairKit,
} from "@/api/hooks/useRepairCatalog";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";
import { formatQuantity } from "@/shared/quantity";

function KitEditor({
  close,
  previous,
  published,
}: {
  close: () => void;
  previous?: RepairKit;
  published: (kit: RepairKit) => void;
}) {
  const [form] = Form.useForm<KitWrite>();
  const publish = usePublishKit();
  return (
    <Modal
      width={700}
      title={
        previous
          ? "Новая версия · " + previous.code + " · на основе версии " + previous.version
          : "Новый комплект ремонта"
      }
      open
      onCancel={close}
      okText="Опубликовать"
      cancelText="Отмена"
      confirmLoading={publish.isPending}
      onOk={() => form.submit()}
    >
      {publish.isError && <Alert type="error" message={getApiErrorDetail(publish.error)} />}
      <Form
        form={form}
        layout="vertical"
        initialValues={previous ?? { items: [{ quantity: "1" }] }}
        onFinish={(fields) => {
          const ids = fields.items.map((row) => row.part);
          if (new Set(ids).size !== ids.length) {
            form.setFields(
              ids.flatMap((id, index) =>
                ids.indexOf(id) !== index
                  ? [{ name: ["items", index, "part"], errors: ["Деталь повторяется"] }]
                  : [],
              ),
            );
            return;
          }
          void publish
            .mutateAsync({
              ...fields,
              items: fields.items.map(({ part, quantity }) => ({ part, quantity })),
              base_version: previous?.version ?? 0,
            })
            .then(({ data }) => published(data))
            .catch(() => undefined);
        }}
      >
        <Form.Item label="Код" name="code" rules={[{ required: true }]}>
          <Input disabled={!!previous} maxLength={48} />
        </Form.Item>
        <Form.Item label="Название" name="name" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item label="Ревизия платы" name="board">
          <EquipmentSelect path="board-revisions" />
        </Form.Item>
        <Form.List name="items">
          {(fields, { add, remove }) => (
            <>
              {fields.map((field) => (
                <div className="kit-line" key={field.key}>
                  <Form.Item
                    label="Запчасть"
                    name={[field.name, "part"]}
                    rules={[{ required: true }]}
                  >
                    <EntitySelect
                      entity="part"
                      extraOptions={previous?.items.map((i) => ({
                        value: i.part,
                        label: i.part_article + " · " + i.part_name,
                      }))}
                    />
                  </Form.Item>
                  <Form.Item
                    label="Количество"
                    name={[field.name, "quantity"]}
                    rules={[{ required: true }]}
                  >
                    <InputNumber stringMode min="0.001" precision={3} />
                  </Form.Item>
                  <Button onClick={() => remove(field.name)} disabled={fields.length < 2}>
                    Убрать строку
                  </Button>
                </div>
              ))}
              <Button onClick={() => add({ quantity: "1" })} disabled={fields.length >= 50}>
                Добавить запчасть
              </Button>
            </>
          )}
        </Form.List>
      </Form>
    </Modal>
  );
}

function KitAvailability({ kit }: { kit: RepairKit }) {
  const result = useKitAvailability(kit.id);
  return (
    <>
      {result.isError && <Alert type="error" message={getApiErrorDetail(result.error)} />}
      <Table
        loading={result.isLoading}
        dataSource={result.data}
        rowKey="part"
        size="small"
        pagination={false}
        columns={[
          {
            title: "Запчасть",
            render: (_, row) =>
              [row.part_article, kit.items.find((i) => i.part === row.part)?.part_name].join(" · "),
          },
          {
            title: "Требуется",
            render: (_, item) =>
              formatQuantity(item.required) +
              " " +
              (kit.items.find((i) => i.part === item.part)?.unit ?? ""),
          },
          {
            title: "Не хватает",
            render: (_, row) =>
              formatQuantity(
                Decimal.max(0, new Decimal(row.required).minus(row.available)).toFixed(),
              ),
          },
          {
            title: "Свободно на основном складе",
            render: (_, item) => (
              <Tag color={new Decimal(item.available).lt(item.required) ? "orange" : "green"}>
                {formatQuantity(item.available)}
              </Tag>
            ),
          },
        ]}
      />
    </>
  );
}

export function RepairKitsDialog({
  close,
  order,
}: {
  close: () => void;
  order?: { id: number; board_revision?: number | null };
}) {
  const { role } = useAuth();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<RepairKit>();
  const [editor, setEditor] = useState<RepairKit | "new">();
  const kits = useRepairKits(search, page);
  const apply = useApplyKit(order?.id);
  const fits = selected && (!selected.board || order?.board_revision === selected.board);
  return (
    <Modal
      open
      width={720}
      title="Комплекты ремонта"
      onCancel={close}
      footer={order ? undefined : null}
      okText="Добавить потребности"
      cancelText="Отмена"
      okButtonProps={{ disabled: !fits }}
      confirmLoading={apply.isPending}
      onOk={() =>
        selected &&
        void apply
          .mutateAsync(selected.id)
          .then(close)
          .catch(() => undefined)
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {kits.isError && <Alert type="error" message={getApiErrorDetail(kits.error)} />}
        {apply.isError && <Alert type="error" message={getApiErrorDetail(apply.error)} />}
        <Space wrap>
          <Select
            style={{ width: "min(330px,70vw)" }}
            aria-label="Выбор комплекта"
            showSearch
            filterOption={false}
            onSearch={(term) => {
              setSearch(term);
              setPage(1);
            }}
            placeholder="Название или код комплекта"
            popupMatchSelectWidth={false}
            value={
              selected
                ? { value: selected.id, label: `${selected.name} · версия ${selected.version}` }
                : undefined
            }
            labelInValue
            onChange={({ value }) =>
              setSelected(kits.data?.results.find((row) => row.id === value))
            }
            options={kits.data?.results.map((row) => ({
              value: row.id,
              label: `${row.code} · ${row.name} · версия ${row.version}`,
            }))}
            loading={kits.isFetching}
          />
          {page > 1 && <Button onClick={() => setPage(page - 1)}>Назад</Button>}
          {page * 25 < (kits.data?.count ?? 0) && (
            <Button onClick={() => setPage(page + 1)}>Далее</Button>
          )}
          {!order && role === "admin" && (
            <>
              <Button onClick={() => setEditor("new")}>Новый комплект</Button>
              {selected && <Button onClick={() => setEditor(selected)}>Создать версию</Button>}
            </>
          )}
        </Space>
        {order && selected && !fits && (
          <Alert type="warning" message="Комплект предназначен для другой ревизии платы." />
        )}
        {selected && (
          <>
            <strong>
              {selected.code} · {selected.name} · версия {selected.version}
            </strong>
            <div>
              {[
                selected.board_code || "Без привязки к плате",
                selected.board_version,
                new Date(selected.created_at).toLocaleDateString("ru-RU"),
              ]
                .filter(Boolean)
                .join(" · ")}
            </div>
            <KitAvailability kit={selected} />
          </>
        )}
      </Space>
      {editor && (
        <KitEditor
          published={(kit) => {
            setEditor(undefined);
            setSelected(kit);
            setSearch(kit.code);
            setPage(1);
          }}
          previous={editor === "new" ? undefined : editor}
          close={() => setEditor(undefined)}
        />
      )}
    </Modal>
  );
}
