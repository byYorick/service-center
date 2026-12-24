import { Alert, Card, Col, Form, Input, InputNumber, Modal, Row, Select, Space } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useQualityTemplates, useSaveProtocol, type QualityResult } from "@/api/hooks/useQuality";
import { notification } from "@/shared/feedback";

const STATUS_OPTIONS = [
  { value: "pass", label: "Пройдено" },
  { value: "fail", label: "Не пройдено" },
  { value: "not_applicable", label: "Неприменимо" },
];

type FormValues = { results: Record<string, Omit<QualityResult, "item_code">> };

export function ProtocolForm({
  order,
  close,
  canApproveException,
}: {
  order: number;
  close: () => void;
  canApproveException: boolean;
}) {
  const [form] = Form.useForm<FormValues>();
  const [templateId, setTemplateId] = useState<number>();
  const templates = useQualityTemplates(order);
  const save = useSaveProtocol(order);
  const template = templates.data?.results.find((row) => row.id === templateId);
  return (
    <Modal
      title="Новый протокол испытаний"
      open
      width={820}
      onCancel={() => {
        if (!save.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Зафиксировать испытания"
      cancelText="Отмена"
      okButtonProps={{ disabled: !template }}
      confirmLoading={save.isPending}
    >
      {templates.error && <Alert type="error" message={getApiErrorDetail(templates.error)} />}
      <Form.Item label="Шаблон испытаний" htmlFor="quality-template">
        <Select
          id="quality-template"
          value={templateId}
          loading={templates.isFetching}
          options={templates.data?.results.map((row) => ({
            value: row.id,
            label: `${row.name} · версия ${row.version}`,
          }))}
          onChange={(id) => {
            setTemplateId(id);
            form.resetFields();
          }}
        />
      </Form.Item>
      <Form<FormValues>
        form={form}
        layout="vertical"
        onFinish={async ({ results = {} }) => {
          if (!template) return;
          try {
            const rows = template.items.flatMap(({ code }) => {
              const row = results[code];
              if (!row?.status) return [];
              return [
                {
                  ...row,
                  item_code: code,
                  measured: row.measured?.trim().replace(",", ".") || null,
                },
              ];
            });
            if (rows.length === 0) {
              notification.error({ message: "Зафиксируйте результат хотя бы одного испытания" });
              return;
            }
            const failures = rows.filter((row) => row.status === "fail");
            if (failures.length && !failures.some((row) => row.note?.trim())) {
              const name: ["results", string, "note"] = ["results", failures[0].item_code, "note"];
              form.setFields([{ name, errors: ["Укажите причину возврата в ремонт"] }]);
              form.scrollToField(name, { focus: true });
              return;
            }
            const protocol = await save.mutateAsync({ template: template.id, results: rows });
            notification.success({
              message:
                protocol.outcome === "fail"
                  ? "Заказ возвращён в ремонт"
                  : "Испытания зафиксированы",
            });
            close();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить протокол"),
            });
          }
        }}
      >
        <Space direction="vertical" style={{ width: "100%" }}>
          {template?.items.map((item) => (
            <Card
              key={item.code}
              title={item.label}
              size="small"
              extra={item.required ? "Обязательное" : undefined}
            >
              <Row gutter={12}>
                <Col xs={24} sm={12}>
                  <Form.Item name={["results", item.code, "status"]} label="Результат">
                    <Select
                      allowClear
                      placeholder="Не проведено"
                      options={STATUS_OPTIONS.filter(
                        (option) => canApproveException || option.value !== "not_applicable",
                      )}
                    />
                  </Form.Item>
                </Col>
                <Col xs={24} sm={12}>
                  <Form.Item name={["results", item.code, "mode"]} label="Режим">
                    <Input maxLength={255} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={6}>
                  <Form.Item
                    name={["results", item.code, "duration_seconds"]}
                    label="Длительность, с"
                  >
                    <InputNumber min={0} max={3153600} precision={0} style={{ width: "100%" }} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={6}>
                  <Form.Item name={["results", item.code, "load"]} label="Нагрузка">
                    <Input maxLength={128} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={6}>
                  <Form.Item name={["results", item.code, "measured"]} label="Измерено">
                    <Input inputMode="decimal" />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={6}>
                  <Form.Item name={["results", item.code, "unit"]} label="Единица">
                    <Input maxLength={32} />
                  </Form.Item>
                </Col>
              </Row>
              {canApproveException && (
                <Form.Item
                  noStyle
                  shouldUpdate={(previous, current) =>
                    previous.results?.[item.code]?.status !== current.results?.[item.code]?.status
                  }
                >
                  {({ getFieldValue }) =>
                    getFieldValue(["results", item.code, "status"]) === "not_applicable" && (
                      <Form.Item
                        name={["results", item.code, "exception_reason"]}
                        label="Причина неприменимости"
                        preserve={false}
                        rules={[{ required: true, whitespace: true }]}
                      >
                        <Input maxLength={500} />
                      </Form.Item>
                    )
                  }
                </Form.Item>
              )}
              <Form.Item noStyle shouldUpdate>
                {({ getFieldValue }) => (
                  <Form.Item
                    name={["results", item.code, "note"]}
                    label={
                      getFieldValue(["results", item.code, "status"]) === "fail"
                        ? "Причина возврата в ремонт"
                        : "Комментарий"
                    }
                  >
                    <Input.TextArea rows={2} maxLength={500} />
                  </Form.Item>
                )}
              </Form.Item>
            </Card>
          ))}
        </Space>
      </Form>
    </Modal>
  );
}
