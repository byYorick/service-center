import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Form, Input, Modal, Space, Tabs, Typography } from "antd";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useEquipmentList,
  useSaveEquipment,
  type Catalog,
  type CatalogPath,
} from "@/api/hooks/useEquipment";
import { useAuth } from "@/auth/useAuth";
import { PERM_CHANGE_DEVICE, PERM_VIEW_DEVICE, PERM_VIEW_REPAIR_ORDER } from "@/shared/permissions";
import { notification } from "@/shared/feedback";
import { BoardMapDialog } from "./BoardMapDialog";
import { EquipmentSelect } from "./EquipmentSelect";

type Row = Catalog[CatalogPath];
type Values = Record<string, string | number | null>;
type Field = { key: string; label: string; required?: boolean; type?: "date" | "decimal" | "text" };
const sections: Record<CatalogPath, { title: string; filter: string; fields: Field[] }> = {
  "equipment-models": {
    title: "Модели",
    filter: "equipment_model",
    fields: [
      { key: "manufacturer", label: "Производитель", required: true },
      { key: "name", label: "Модель", required: true },
      { key: "kind", label: "Тип", required: true },
      { key: "rated_power_w", label: "Мощность, Вт", type: "decimal" },
      { key: "battery_voltage_v", label: "Напряжение АКБ, В", type: "decimal" },
    ],
  },
  "equipment-revisions": {
    title: "Ревизии",
    filter: "equipment_revision",
    fields: [
      { key: "code", label: "Обозначение", required: true },
      { key: "hardware_revision", label: "Аппаратная версия" },
      { key: "firmware_revision", label: "Версия прошивки" },
      { key: "source", label: "Источник" },
    ],
  },
  "board-revisions": {
    title: "Платы",
    filter: "board_revision",
    fields: [
      { key: "pcb_code", label: "Код PCB", required: true },
      { key: "version", label: "Версия" },
      { key: "functional_block", label: "Функциональный блок" },
      { key: "source", label: "Источник" },
    ],
  },
  "fault-codes": {
    title: "Коды ошибок",
    filter: "fault_code",
    fields: [
      { key: "code", label: "Код", required: true },
      { key: "description", label: "Описание", required: true, type: "text" },
      { key: "source", label: "Источник" },
      { key: "source_date", label: "Дата источника", type: "date" },
    ],
  },
};

function CatalogForm({
  path,
  row,
  close,
}: {
  path: CatalogPath;
  row: Row | true;
  close: () => void;
}) {
  const [form] = Form.useForm<Values>();
  const save = useSaveEquipment();
  const editing = row !== true;
  const model = Form.useWatch("equipment_model", form);
  return (
    <Modal
      title={editing ? "Изменить запись" : "Добавить запись"}
      open
      onCancel={() => {
        if (!save.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form<Values>
        form={form}
        layout="vertical"
        initialValues={editing ? row : {}}
        onValuesChange={(changed) => {
          if ("equipment_model" in changed) form.setFieldValue("equipment_revision", null);
        }}
        onFinish={async (values) => {
          const fields = { ...values };
          for (const field of sections[path].fields) {
            if ((field.type === "date" || field.type === "decimal") && fields[field.key] === "")
              fields[field.key] = null;
          }
          try {
            await save.mutateAsync({ path, id: editing ? row.id : undefined, fields });
            close();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить запись"),
            });
          }
        }}
      >
        {(path === "equipment-revisions" || path === "fault-codes") && (
          <Form.Item name="equipment_model" label="Модель по каталогу" rules={[{ required: true }]}>
            <EquipmentSelect path="equipment-models" disabled={editing} />
          </Form.Item>
        )}
        {(path === "board-revisions" || path === "fault-codes") && (
          <Form.Item
            name="equipment_revision"
            label="Ревизия"
            rules={[{ required: path === "board-revisions" }]}
          >
            <EquipmentSelect
              path="equipment-revisions"
              filters={{
                equipment_model: path === "fault-codes" ? (model ?? undefined) : undefined,
              }}
              disabled={editing || (path === "fault-codes" && !model)}
              placeholder={path === "fault-codes" ? "Все ревизии модели" : undefined}
            />
          </Form.Item>
        )}
        {sections[path].fields.map((field) => (
          <Form.Item
            key={field.key}
            name={field.key}
            label={field.label}
            normalize={
              field.type === "decimal"
                ? (value: string) => value.trim().replace(",", ".")
                : undefined
            }
            rules={[{ required: field.required }]}
          >
            {field.type === "text" ? (
              <Input.TextArea rows={3} />
            ) : (
              <Input
                type={field.type === "date" ? "date" : "text"}
                inputMode={field.type === "decimal" ? "decimal" : undefined}
              />
            )}
          </Form.Item>
        ))}
      </Form>
    </Modal>
  );
}

function CatalogTable({
  path,
  editable,
  history,
  initialSearch,
}: {
  path: CatalogPath;
  editable: boolean;
  history: boolean;
  initialSearch: string;
}) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState(initialSearch);
  const [model, setModel] = useState<number | null>(null);
  const [revision, setRevision] = useState<number | null>(null);
  const [mapBoard, setMapBoard] = useState<number>();
  const [editing, setEditing] = useState<Row | true>();
  const list = useEquipmentList(path, {
    page,
    search,
    equipment_model: model ?? undefined,
    equipment_revision: revision ?? undefined,
  });
  const section = sections[path];
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="Поиск по каталогу"
          defaultValue={initialSearch}
          onSearch={(value) => {
            setSearch(value);
            setPage(1);
          }}
        />
        {(path === "equipment-revisions" || path === "fault-codes") && (
          <div style={{ minWidth: 200 }}>
            <EquipmentSelect
              path="equipment-models"
              value={model}
              placeholder="Все модели"
              onChange={(value) => {
                setModel(value);
                setPage(1);
              }}
            />
          </div>
        )}
        {path === "board-revisions" && (
          <div style={{ minWidth: 200 }}>
            <EquipmentSelect
              path="equipment-revisions"
              value={revision}
              placeholder="Все ревизии"
              onChange={(value) => {
                setRevision(value);
                setPage(1);
              }}
            />
          </div>
        )}
        {editable && (
          <Button type="primary" onClick={() => setEditing(true)}>
            Добавить запись
          </Button>
        )}
      </Space>
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<Row>
        rowKey="id"
        size="small"
        dataSource={list.data?.results}
        loading={list.isFetching}
        pagination={{
          current: page,
          pageSize: 25,
          total: list.data?.count,
          showSizeChanger: false,
          onChange: setPage,
        }}
        columns={[
          ...(path === "equipment-models"
            ? []
            : [{ title: "Модель", dataIndex: "equipment_model_name" }]),
          ...(path === "board-revisions" || path === "fault-codes"
            ? [
                {
                  title: "Ревизия",
                  dataIndex: "equipment_revision_code",
                  render: (value: string | null) => value ?? "Все ревизии модели",
                },
              ]
            : []),
          ...section.fields.map((field) => ({
            title: field.label,
            dataIndex: field.key,
            render: (value?: string) => value || "—",
          })),
          {
            title: "",
            render: (_, row) => (
              <Space>
                {path === "board-revisions" && (
                  <Button type="link" onClick={() => setMapBoard(row.id)}>
                    Карта платы
                  </Button>
                )}
                {history && (
                  <Link to={`/orders?${section.filter}=${row.id}`}>История ремонтов</Link>
                )}
                {editable && (
                  <Button type="link" onClick={() => setEditing(row)}>
                    Изменить
                  </Button>
                )}
              </Space>
            ),
          },
        ]}
      />
      {mapBoard !== undefined && (
        <BoardMapDialog board={mapBoard} editable={editable} close={() => setMapBoard(undefined)} />
      )}
      {editing && <CatalogForm path={path} row={editing} close={() => setEditing(undefined)} />}
    </Space>
  );
}

export function EquipmentPage() {
  const { hasPermission } = useAuth();
  const [params, setParams] = useSearchParams();
  const requested = params.get("tab");
  const tab = requested && Object.hasOwn(sections, requested) ? requested : "equipment-models";
  const initialSearch = params.get("search") ?? "";
  if (!hasPermission(PERM_VIEW_DEVICE))
    return <Alert type="error" message="Недостаточно прав для просмотра оборудования" />;
  return (
    <>
      <Typography.Title level={3}>Каталог оборудования</Typography.Title>
      <Tabs
        activeKey={tab}
        onChange={(next) => setParams({ tab: next })}
        destroyOnHidden
        items={(Object.keys(sections) as CatalogPath[]).map((path) => ({
          key: path,
          label: sections[path].title,
          children: (
            <CatalogTable
              key={`${path}:${path === tab ? initialSearch : ""}`}
              path={path}
              initialSearch={path === tab ? initialSearch : ""}
              editable={hasPermission(PERM_CHANGE_DEVICE)}
              history={hasPermission(PERM_VIEW_REPAIR_ORDER)}
            />
          ),
        }))}
      />
    </>
  );
}
