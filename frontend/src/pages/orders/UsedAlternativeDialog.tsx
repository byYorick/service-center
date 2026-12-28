import { usePart } from "@/api/hooks/useParts";
import { Alert, Button, Form, Modal, Select } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useSetOrderPartAlternative } from "@/api/hooks/useOrders";
import { useAlternatives } from "@/api/hooks/useRepairCatalog";
import type { OrderPart } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";

export function UsedAlternativeDialog({
  order,
  line,
  board,
  close,
}: {
  order: number;
  line: OrderPart;
  board: number | null | undefined;
  close: () => void;
}) {
  const [original, setOriginal] = useState<number | null>(null);
  const [selected, setSelected] = useState<number>();
  const alternatives = useAlternatives(original ?? 0, 1, line.part);
  const source = usePart(original ?? 0);
  const change = useSetOrderPartAlternative(order, line.id);
  const options = alternatives.data?.results.filter(
    (row) =>
      (row.status === "verified" || row.status === "conditional") &&
      (row.board == null || row.board === board),
  );
  const chosen = options?.find((row) => row.id === selected);

  async function save(value: number | null) {
    try {
      await change.mutateAsync(value);
      notification.success({
        message: value == null ? "Отметка об аналоге снята" : "Применение аналога зафиксировано",
      });
      close();
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось сохранить аналог") });
    }
  }

  return (
    <Modal
      open
      title={`Аналог в ремонте · ${line.part_article}`}
      onCancel={close}
      okText="Зафиксировать"
      cancelText="Отмена"
      okButtonProps={{ disabled: !chosen || !source.data }}
      confirmLoading={change.isPending}
      onOk={() => {
        if (chosen) void save(chosen.id);
      }}
    >
      <Form layout="vertical">
        <Form.Item label="Какую деталь заменили">
          <EntitySelect
            entity="part"
            placeholder="Исходная деталь"
            value={original}
            onChange={(value) => {
              setOriginal(value);
              setSelected(undefined);
            }}
          />
        </Form.Item>
        <Form.Item label="Направленная замена">
          <Select
            value={selected}
            disabled={!original}
            loading={alternatives.isFetching}
            onChange={setSelected}
            options={options?.map((row) => ({
              value: row.id,
              label: row.board ? `${row.source} · для этой платы` : row.source,
            }))}
            notFoundContent="Подходящих замен нет"
          />
        </Form.Item>
      </Form>
      {alternatives.error && <Alert type="error" message={getApiErrorDetail(alternatives.error)} />}
      {chosen && source.data && (
        <p>
          Замена {source.data.article} → {chosen.replacement_article}
        </p>
      )}
      {chosen?.conditions && <Alert type="info" message={chosen.conditions} />}
      {line.alternative != null && (
        <Button type="link" loading={change.isPending} onClick={() => void save(null)}>
          Убрать отметку о применении аналога
        </Button>
      )}
    </Modal>
  );
}
