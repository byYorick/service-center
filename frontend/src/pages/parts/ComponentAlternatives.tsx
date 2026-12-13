import { Alert, Button, Form, Input, Modal, Select, Space, Table, Tag } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useComponent, type ParameterValue } from "@/api/hooks/useComponents";
import {
  useAlternatives,
  useSaveAlternative,
  type Alternative,
  type AlternativeWrite,
} from "@/api/hooks/useRepairCatalog";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";
import { valueLabel } from "./parameterValue";

const labels = {
  candidate: "Кандидат",
  conditional: "Условная замена",
  verified: "Подтверждён",
  rejected: "Отклонён",
};

function AlternativeForm({
  part,
  row,
  close,
}: {
  part: number;
  row?: Alternative;
  close: () => void;
}) {
  const [form] = Form.useForm<AlternativeWrite>();
  const save = useSaveAlternative(part, row?.id);
  return (
    <Modal
      title={row ? "Проверка аналога" : "Новый аналог"}
      open
      onCancel={close}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      {save.isError && <Alert type="error" message={getApiErrorDetail(save.error)} />}
      <Form
        form={form}
        layout="vertical"
        initialValues={row ?? { status: "candidate" }}
        onFinish={(fields) =>
          void save
            .mutateAsync(fields)
            .then(close)
            .catch(() => undefined)
        }
      >
        {!row && (
          <>
            <Form.Item name="replacement" label="Аналог" rules={[{ required: true }]}>
              <EntitySelect entity="part" />
            </Form.Item>
            <Form.Item name="board" label="Ревизия платы">
              <EquipmentSelect path="board-revisions" />
            </Form.Item>
          </>
        )}
        <Form.Item name="status" label="Статус проверки" rules={[{ required: true }]}>
          <Select options={Object.entries(labels).map(([value, label]) => ({ value, label }))} />
        </Form.Item>
        <Form.Item name="source" label="Источник" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={255} />
        </Form.Item>
        <Form.Item name="conditions" label="Условия и ограничения">
          <Input.TextArea maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function Comparison({
  row,
  base,
  close,
}: {
  row: Alternative;
  base: ParameterValue[];
  close: () => void;
}) {
  const replacement = useComponent(row.replacement, false);
  const target = new Map(
    replacement.data?.parameters.map((value) => [value.definition.code, value]),
  );
  const source = new Map(base.map((value) => [value.definition.code, value]));
  const codes = [...new Set([...source.keys(), ...target.keys()])];
  return (
    <Modal open onCancel={close} footer={null} title={`Сравнение с ${row.replacement_article}`}>
      {replacement.isError && <Alert type="error" message={getApiErrorDetail(replacement.error)} />}
      <Table
        rowKey="code"
        size="small"
        pagination={false}
        loading={replacement.isLoading}
        dataSource={codes.map((code) => ({
          code,
          original: source.get(code),
          analog: target.get(code),
        }))}
        columns={[
          {
            title: "Параметр",
            render: (_, item) => item.original?.definition.name ?? item.analog?.definition.name,
          },
          {
            title: "Исходная запчасть",
            render: (_, item) => (item.original ? valueLabel(item.original) : "Неизвестно"),
          },
          {
            title: "Аналог",
            render: (_, item) => (item.analog ? valueLabel(item.analog) : "Неизвестно"),
          },
        ]}
      />
    </Modal>
  );
}

export function ComponentAlternatives({ part, base }: { part: number; base: ParameterValue[] }) {
  const { role } = useAuth();
  const [page, setPage] = useState(1);
  const [editor, setEditor] = useState<Alternative | "new">();
  const [comparison, setComparison] = useState<Alternative>();
  const alternatives = useAlternatives(part, page);
  return (
    <>
      {alternatives.isError && (
        <Alert type="error" message={getApiErrorDetail(alternatives.error)} />
      )}
      <Table<Alternative>
        rowKey="id"
        size="small"
        loading={alternatives.isLoading}
        title={() => (
          <Space>
            Аналоги{" "}
            {role === "admin" && <Button onClick={() => setEditor("new")}>Добавить аналог</Button>}
          </Space>
        )}
        dataSource={alternatives.data?.results}
        locale={{ emptyText: "Аналогов нет" }}
        pagination={{
          current: page,
          total: alternatives.data?.count,
          pageSize: 25,
          onChange: setPage,
        }}
        columns={[
          {
            title: "Артикул",
            render: (_, row) => `${row.replacement_article} · ${row.replacement_name}`,
          },
          {
            title: "Применимость",
            render: (_, row) => (
              <Space direction="vertical" size={0}>
                <Tag color={row.status === "verified" ? "green" : undefined}>
                  {labels[row.status]}
                </Tag>
                <span>{row.board_code ? `Плата ${row.board_code}` : "Без привязки к плате"}</span>
                <span>{row.conditions || row.source}</span>
                {row.conditions && <span>{row.source}</span>}
              </Space>
            ),
          },
          {
            title: "",
            render: (_, row) => (
              <Space wrap>
                <Button type="link" onClick={() => setComparison(row)}>
                  Сравнить
                </Button>
                {role === "admin" && (
                  <Button type="link" onClick={() => setEditor(row)}>
                    Проверка
                  </Button>
                )}
              </Space>
            ),
          },
        ]}
      />
      {editor && (
        <AlternativeForm
          part={part}
          row={editor === "new" ? undefined : editor}
          close={() => setEditor(undefined)}
        />
      )}
      {comparison && (
        <Comparison row={comparison} base={base} close={() => setComparison(undefined)} />
      )}
    </>
  );
}
