import { Alert, Button, Card, Form, Input, InputNumber, Select, Space, Typography } from "antd";
import { useEffect, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { uploadOrderAttachment } from "@/api/hooks/useDiagnostics";
import { useQualityTemplates, useSaveProtocol, type QualityResult } from "@/api/hooks/useQuality";
import { CaptureBar } from "@/components/MediaCapture/CaptureBar";
import type { CapturedMedia } from "@/components/MediaCapture/MediaCapture";
import { notification } from "@/shared/feedback";

type ItemMedia = Record<string, CapturedMedia[]>;

export function ProtocolForm({
  order,
  close,
  canApproveException,
}: {
  order: number;
  close: () => void;
  canApproveException: boolean;
}) {
  const [templateId, setTemplateId] = useState<number>();
  const [results, setResults] = useState<Record<string, Partial<QualityResult>>>({});
  const [media, setMedia] = useState<ItemMedia>({});
  const templates = useQualityTemplates(order);
  const save = useSaveProtocol(order);
  const [submitting, setSubmitting] = useState(false);
  const template = templates.data?.results.find((row) => row.id === templateId);

  useEffect(() => {
    if (!templateId && templates.data?.results.length === 1)
      setTemplateId(templates.data.results[0].id);
  }, [templateId, templates.data]);

  async function submit() {
    if (!template) return;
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
      notification.error({ message: "Отметьте результат хотя бы одной проверки" });
      return;
    }
    const failures = rows.filter((row) => row.status === "fail");
    if (failures.length && !failures.some((row) => row.note?.trim())) {
      notification.error({ message: "Укажите причину возврата в ремонт" });
      return;
    }
    const required = template.items.filter((item) => item.required).map((item) => item.code);
    if (!failures.length && required.some((code) => !rows.some((row) => row.item_code === code))) {
      notification.error({ message: "Заполните обязательные пункты" });
      return;
    }
    if (rows.some((row) => row.measured && !row.unit?.trim())) {
      notification.error({ message: "Укажите единицу измерения" });
      return;
    }
    if (rows.some((row) => row.status === "not_applicable" && !row.exception_reason?.trim())) {
      notification.error({ message: "Укажите причину неприменимости" });
      return;
    }
    if (submitting) return;
    setSubmitting(true);
    try {
      for (const item of template.items) {
        for (const captured of media[item.code] ?? []) {
          const data = new FormData();
          data.set("file", captured.file);
          data.set("kind", "quality");
          data.set("item_code", item.code);
          if (captured.source) data.set("source", captured.source);
          await uploadOrderAttachment(order, data);
        }
      }
      const protocol = await save.mutateAsync({
        template: template.id,
        results: rows as QualityResult[],
      });
      notification.success({
        message:
          protocol.outcome === "fail" ? "Заказ возвращён в ремонт" : "Испытания зафиксированы",
      });
      close();
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось сохранить протокол"),
      });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {templates.error && <Alert type="error" message={getApiErrorDetail(templates.error)} />}
      {(templates.data?.results.length ?? 0) > 1 && (
        <Select
          aria-label="Шаблон испытаний"
          value={templateId}
          loading={templates.isFetching}
          options={templates.data?.results.map((row) => ({
            value: row.id,
            label: `${row.name} · версия ${row.version}`,
          }))}
          onChange={(id) => {
            setTemplateId(id);
            setResults({});
            setMedia({});
          }}
        />
      )}
      {template && (
        <Typography.Text type="secondary">
          {template.name} · версия {template.version}
        </Typography.Text>
      )}
      {template?.items.map((item) => {
        const row = results[item.code] ?? {};
        return (
          <Card key={item.code} size="small" title={item.label}>
            <Space wrap>
              <Button
                type={row.status === "pass" ? "primary" : "default"}
                onClick={() =>
                  setResults((current) => ({
                    ...current,
                    [item.code]: { ...current[item.code], status: "pass" },
                  }))
                }
              >
                Пройдено
              </Button>
              <Button
                danger={row.status === "fail"}
                type={row.status === "fail" ? "primary" : "default"}
                onClick={() =>
                  setResults((current) => ({
                    ...current,
                    [item.code]: { ...current[item.code], status: "fail" },
                  }))
                }
              >
                Не пройдено
              </Button>
              {canApproveException && (
                <Button
                  type={row.status === "not_applicable" ? "primary" : "default"}
                  onClick={() =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], status: "not_applicable" },
                    }))
                  }
                >
                  Неприменимо
                </Button>
              )}
            </Space>
            {item.needs_mode && (
              <Form.Item label="Режим">
                <Input
                  aria-label="Режим"
                  maxLength={255}
                  value={row.mode}
                  onChange={(event) =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], mode: event.target.value },
                    }))
                  }
                />
              </Form.Item>
            )}
            {item.needs_load && (
              <Form.Item label="Нагрузка">
                <Input
                  aria-label="Нагрузка"
                  maxLength={128}
                  value={row.load}
                  onChange={(event) =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], load: event.target.value },
                    }))
                  }
                />
              </Form.Item>
            )}
            {item.needs_duration && (
              <Form.Item label="Длительность, с">
                <InputNumber
                  aria-label="Длительность, с"
                  min={0}
                  max={3153600}
                  precision={0}
                  value={row.duration_seconds}
                  onChange={(value) =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], duration_seconds: value ?? undefined },
                    }))
                  }
                />
              </Form.Item>
            )}
            {item.needs_measurement && (
              <Space>
                <Form.Item label="Измерено">
                  <Input
                    aria-label="Измерено"
                    inputMode="decimal"
                    value={row.measured ?? ""}
                    onChange={(event) =>
                      setResults((current) => ({
                        ...current,
                        [item.code]: { ...current[item.code], measured: event.target.value },
                      }))
                    }
                  />
                </Form.Item>
                <Form.Item label="Единица">
                  <Input
                    aria-label="Единица"
                    maxLength={32}
                    value={row.unit}
                    onChange={(event) =>
                      setResults((current) => ({
                        ...current,
                        [item.code]: { ...current[item.code], unit: event.target.value },
                      }))
                    }
                  />
                </Form.Item>
              </Space>
            )}
            {row.status === "fail" && (
              <Form.Item label="Причина возврата в ремонт">
                <Input.TextArea
                  aria-label="Причина возврата в ремонт"
                  rows={2}
                  maxLength={500}
                  value={row.note}
                  onChange={(event) =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], note: event.target.value },
                    }))
                  }
                />
              </Form.Item>
            )}
            {row.status === "not_applicable" && (
              <Form.Item label="Причина неприменимости">
                <Input
                  aria-label="Причина неприменимости"
                  maxLength={500}
                  value={row.exception_reason}
                  onChange={(event) =>
                    setResults((current) => ({
                      ...current,
                      [item.code]: { ...current[item.code], exception_reason: event.target.value },
                    }))
                  }
                />
              </Form.Item>
            )}
            <CaptureBar
              items={media[item.code] ?? []}
              onAdd={(captured) =>
                setMedia((current) => ({
                  ...current,
                  [item.code]: [...(current[item.code] ?? []), captured],
                }))
              }
              onRemove={(index) =>
                setMedia((current) => ({
                  ...current,
                  [item.code]: (current[item.code] ?? []).filter((_, i) => i !== index),
                }))
              }
            />
          </Card>
        );
      })}
      {template && (
        <Space>
          <Button onClick={close}>Отмена</Button>
          <Button
            type="primary"
            loading={submitting || save.isPending}
            onClick={() => void submit()}
          >
            Зафиксировать испытания
          </Button>
        </Space>
      )}
    </Space>
  );
}
