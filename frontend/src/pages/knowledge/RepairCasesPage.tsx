import {
  Alert,
  Button,
  Card,
  Checkbox,
  Descriptions,
  Input,
  Pagination,
  Space,
  Tag,
  Typography,
} from "antd";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useRepairCases, type RepairCase } from "@/api/hooks/useQuality";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";
import { PERM_VIEW_REPAIR_ORDER } from "@/shared/permissions";

import { CaseHistory } from "./CaseHistory";

function CasesList() {
  const { role } = useAuth();
  const [history, setHistory] = useState<RepairCase>();
  const [includeRetired, setIncludeRetired] = useState(false);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [model, setModel] = useState<number | null>(null);
  const [revision, setRevision] = useState<number | null>(null);
  const [fault, setFault] = useState<number | null>(null);
  const [params] = useSearchParams();
  const [part, setPart] = useState<number | null>(() => {
    const raw = params.get("part");
    return raw && /^\d+$/.test(raw) ? Number(raw) : null;
  });
  const cases = useRepairCases({
    page,
    search,
    equipment_model: model,
    equipment_revision: revision,
    fault_code: fault,
    part,
    include_retired: includeRetired ? 1 : undefined,
  });
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="Симптом, причина или решение"
          onSearch={(value) => {
            setSearch(value);
            setPage(1);
          }}
        />
        <div style={{ minWidth: 180 }}>
          <EquipmentSelect
            path="equipment-models"
            value={model}
            placeholder="Модель"
            onChange={(value) => {
              setModel(value);
              setRevision(null);
              setFault(null);
              setPage(1);
            }}
          />
        </div>
        <div style={{ minWidth: 180 }}>
          <EquipmentSelect
            path="equipment-revisions"
            value={revision}
            placeholder="Ревизия"
            disabled={!model}
            filters={{ equipment_model: model }}
            onChange={(value) => {
              setRevision(value);
              setFault(null);
              setPage(1);
            }}
          />
        </div>
        <div style={{ minWidth: 165 }}>
          <EquipmentSelect
            path="fault-codes"
            value={fault}
            placeholder="Код ошибки"
            disabled={!model}
            filters={{ equipment_model: model, applies_to: revision ?? undefined }}
            onChange={(value) => {
              setFault(value);
              setPage(1);
            }}
          />
        </div>
        <div style={{ minWidth: 175 }}>
          <EntitySelect
            entity="part"
            value={part}
            placeholder="Компонент"
            onChange={(value) => {
              setPart(value);
              setPage(1);
            }}
          />
        </div>
      </Space>
      {role === "admin" && (
        <Checkbox
          checked={includeRetired}
          onChange={({ target }) => {
            setIncludeRetired(target.checked);
            setPage(1);
          }}
        >
          Включить снятые с публикации
        </Checkbox>
      )}
      {cases.error && <Alert type="error" message={getApiErrorDetail(cases.error)} />}
      {cases.isFetching && <Typography.Text>Загрузка…</Typography.Text>}
      {cases.data?.count === 0 && (
        <Typography.Text type="secondary">Подходящих случаев ремонта нет</Typography.Text>
      )}
      {cases.data?.results.map((entry) => (
        <Card
          key={entry.id}
          title={<span style={{ whiteSpace: "normal" }}>{entry.symptom}</span>}
          size="small"
          extra={
            <Button type="link" onClick={() => setHistory(entry)}>
              Версии и файлы
            </Button>
          }
        >
          <Space wrap style={{ marginBottom: 8 }}>
            {[
              entry.equipment_model_name,
              entry.equipment_revision_code,
              entry.fault_code_label,
              entry.part_article,
              ...entry.tags,
            ]
              .filter(Boolean)
              .map((tag, index) => (
                <Tag key={index}>{tag}</Tag>
              ))}
          </Space>
          <Descriptions size="small" column={1}>
            <Descriptions.Item label="Причина">{entry.cause}</Descriptions.Item>
            <Descriptions.Item label="Решение">{entry.action}</Descriptions.Item>
            <Descriptions.Item label="Результат">{entry.outcome}</Descriptions.Item>
          </Descriptions>
        </Card>
      ))}
      {history && (
        <CaseHistory
          entry={cases.data?.results.find((row) => row.id === history.id) ?? history}
          admin={role === "admin"}
          close={() => setHistory(undefined)}
        />
      )}
      <Pagination
        current={page}
        total={cases.data?.count}
        pageSize={25}
        onChange={setPage}
        showSizeChanger={false}
        hideOnSinglePage
      />
    </Space>
  );
}

export function RepairCasesPage() {
  const { hasPermission } = useAuth();
  if (!hasPermission(PERM_VIEW_REPAIR_ORDER))
    return <Alert type="error" message="Недостаточно прав для просмотра случаев ремонта" />;
  return (
    <>
      <Typography.Title level={3}>База знаний</Typography.Title>
      <CasesList />
    </>
  );
}
