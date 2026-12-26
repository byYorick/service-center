import { Button, Col, Form, Input, Modal, Row, Select, Space } from "antd";
import { useState } from "react";
import type { Diagnostic, DiagnosticCreate, DiagnosticEdit } from "@/api/hooks/useDiagnostics";
import { getApiErrorDetail } from "@/api/errors";
import { useDiagnosticTemplates, useWriteTechnical } from "@/api/hooks/useDiagnostics";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import { notification } from "@/shared/feedback";
import { ENTRY_KINDS, RESULTS } from "./labels";

type EditorValues = DiagnosticCreate & { reason?: string };

export function JournalEditor({
  order,
  close,
  entry,
  addendum,
}: {
  order: number;
  close: () => void;
  entry?: Diagnostic;
  addendum?: boolean;
}) {
  const [form] = Form.useForm<EditorValues>();
  const [template, setTemplate] = useState<number>();
  const kind = Form.useWatch("kind", form);
  const templates = useDiagnosticTemplates(order, !entry && !addendum && kind === "check");
  const save = useWriteTechnical(order);
  return (
    <Modal
      title={
        addendum
          ? "Дополнение к закрытому заказу"
          : entry
            ? "Исправить запись"
            : "Запись диагностики"
      }
      width={760}
      open
      onCancel={() => {
        if (!save.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form<EditorValues>
        form={form}
        layout="vertical"
        initialValues={
          entry ? { ...entry, reason: "" } : { kind: "check", result: "recorded", measurements: [] }
        }
        onFinish={async ({ kind, reason, ...fields }) => {
          try {
            if (addendum) {
              await save.mutateAsync({
                type: "addendum",
                data: { text: fields.text, reason: reason ?? "" },
              });
            } else {
              const data = {
                ...fields,
                measurements: fields.measurements?.map((row) => ({
                  ...row,
                  actual: row.actual?.trim().replace(",", ".") || null,
                })),
              };
              if (entry) {
                const edit: DiagnosticEdit = {
                  ...data,
                  reason: reason ?? "",
                  base_version: entry.version,
                };
                await save.mutateAsync({ type: "revision", entry: entry.entry_id, data: edit });
              } else {
                await save.mutateAsync({
                  type: "entry",
                  data: { ...data, kind, template: kind === "check" ? template : undefined },
                });
              }
            }
            close();
          } catch (error) {
            applyApiFieldErrors(form, error);
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить запись"),
            });
          }
        }}
      >
        {!entry && !addendum && (
          <Form.Item name="kind" label="Тип записи" rules={[{ required: true }]}>
            <Select
              options={Object.entries(ENTRY_KINDS)
                .filter(([value]) => value !== "addendum")
                .map(([value, label]) => ({ value, label }))}
            />
          </Form.Item>
        )}
        {!entry && !addendum && kind === "check" && (
          <Form.Item label="Шаблон диагностики">
            <Select
              allowClear
              value={template}
              loading={templates.isFetching}
              options={templates.data?.results.map((row) => ({
                value: row.id,
                label: `${row.name} · версия ${row.version}`,
              }))}
              onChange={(id) => {
                setTemplate(id);
                const row = templates.data?.results.find((item) => item.id === id);
                if (row)
                  form.setFieldsValue({
                    check_type: row.check_type,
                    conditions: row.conditions,
                    reference: row.reference,
                  });
              }}
            />
          </Form.Item>
        )}
        <Form.Item
          name="text"
          label="Наблюдение или вывод"
          rules={[{ required: true, whitespace: true }]}
        >
          <Input.TextArea rows={3} maxLength={6000} />
        </Form.Item>
        {(entry || addendum) && (
          <Form.Item
            name="reason"
            label="Причина изменения"
            rules={[{ required: true, whitespace: true }]}
          >
            <Input maxLength={500} />
          </Form.Item>
        )}
        {!addendum && <TechnicalFields />}
      </Form>
    </Modal>
  );
}

function TechnicalFields() {
  return (
    <>
      <Row gutter={12}>
        <Col xs={24} sm={12}>
          <Form.Item name="functional_block" label="Блок платы">
            <Input maxLength={128} />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="position" label="Позиция">
            <Input maxLength={64} />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="part" label="Компонент">
            <EntitySelect entity="part" />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="check_type" label="Тип проверки">
            <Input maxLength={128} />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="conditions" label="Условия и режим">
            <Input maxLength={500} />
          </Form.Item>
        </Col>
        <Col xs={24} sm={12}>
          <Form.Item name="reference" label="Источник ожидаемых значений">
            <Input maxLength={500} />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name="result" label="Результат">
        <Select options={Object.entries(RESULTS).map(([value, label]) => ({ value, label }))} />
      </Form.Item>
      <Form.List name="measurements">
        {(rows, { add, remove }) => (
          <Space direction="vertical" style={{ width: "100%" }}>
            {rows.map((row) => (
              <Row key={row.key} gutter={8} align="bottom">
                <Col xs={12} sm={6}>
                  <Form.Item
                    name={[row.name, "name"]}
                    label="Величина"
                    rules={[{ required: true }]}
                  >
                    <Input maxLength={128} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={5}>
                  <Form.Item name={[row.name, "actual"]} label="Измерено">
                    <Input inputMode="decimal" />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={4}>
                  <Form.Item name={[row.name, "unit"]} label="Единица">
                    <Input maxLength={32} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={6}>
                  <Form.Item name={[row.name, "expected"]} label="Ожидалось">
                    <Input maxLength={255} />
                  </Form.Item>
                </Col>
                <Col xs={24} sm={3}>
                  <Button type="link" onClick={() => remove(row.name)} style={{ marginBottom: 24 }}>
                    Убрать
                  </Button>
                </Col>
              </Row>
            ))}
            <Button onClick={() => add()} disabled={rows.length >= 30}>
              Добавить измерение
            </Button>
          </Space>
        )}
      </Form.List>
    </>
  );
}
