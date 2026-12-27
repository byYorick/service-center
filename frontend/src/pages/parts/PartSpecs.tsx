import { Button, Modal, InputNumber, Input, Select, Space, Typography } from "antd";
import { useState } from "react";
import type { ParameterDefinition } from "@/api/hooks/useComponents";
import type { Entry, Specs } from "./partParameters";
import { useRegisterCatalogItem } from "@/api/hooks/useComponents";
import { getApiErrorDetail } from "@/api/errors";
import { notification } from "@/shared/feedback";
import { PERM_CHANGE_PART } from "@/shared/permissions";
import { RoleGate } from "@/components/RoleGate";

export function PartSpecs({
  fields,
  category,
  specs,
  onChange,
}: {
  fields: ParameterDefinition[];
  category: number;
  specs: Specs;
  onChange: (value: Specs) => void;
}) {
  const register = useRegisterCatalogItem();
  const [editing, setEditing] = useState<{ field: ParameterDefinition; item: Entry }>();
  const [custom, setCustom] = useState("");
  async function add() {
    if (!custom.trim()) return;
    if (fields.some((d) => d.name.toLowerCase() === custom.trim().toLowerCase())) {
      notification.warning({ message: "Такой параметр уже есть" });
      return;
    }
    try {
      const key = crypto.getRandomValues(new Uint32Array(2)).join("_");
      await register.mutateAsync({
        registry: "part-parameter-definitions",
        payload: {
          code: "custom_" + key,
          name: custom.trim(),
          kind: "text",
          category_id: category,
          unit: "",
          options: [],
        },
      });
      setCustom("");
    } catch (e) {
      notification.error({ message: getApiErrorDetail(e) });
    }
  }
  return (
    <>
      {fields.length === 0 && (
        <Typography.Text type="secondary">
          У категории нет шаблона характеристик. Добавьте поле или настройте шаблон категории.
        </Typography.Text>
      )}
      <div className="spec-grid">
        {fields.map((d) => {
          const item = specs[d.code] ?? { raw: "", unit: d.unit };
          const change = (next: Partial<Entry>) =>
            onChange({ ...specs, [d.code]: { ...item, ...next } });
          const numeric = d.kind === "number" || d.kind === "range";
          return (
            <div key={d.code}>
              <div className="spec-caption">
                <Typography.Text>{d.name}</Typography.Text>
                <Button
                  type="link"
                  size="small"
                  aria-label={"Источник · " + d.name}
                  title="Источник, условия и достоверность"
                  onClick={() => setEditing({ field: d, item })}
                >
                  {item.confidence != null
                    ? item.confidence + "%"
                    : item.source || item.conditions
                      ? "Данные"
                      : "＋"}
                </Button>
              </div>
              <Space.Compact block>
                {d.kind === "enum" || d.kind === "boolean" ? (
                  <Select
                    aria-label={d.name}
                    allowClear
                    style={{ width: "100%" }}
                    options={(d.kind === "boolean" ? ["Да", "Нет"] : d.options).map((value) => ({
                      value,
                      label: value,
                    }))}
                    value={item.raw || undefined}
                    onChange={(value) => change({ raw: value ?? "" })}
                  />
                ) : (
                  <Input
                    aria-label={d.name}
                    maxLength={numeric ? 65 : 255}
                    inputMode={numeric ? "decimal" : "text"}
                    value={item.raw}
                    onChange={(e) => change({ raw: e.target.value })}
                  />
                )}
                {d.kind === "range" && (
                  <Input
                    aria-label={d.name + " до"}
                    placeholder="до"
                    value={item.end}
                    onChange={(e) => change({ end: e.target.value })}
                  />
                )}
                {d.unit && (
                  <Select
                    aria-label={"Единица · " + d.name}
                    style={{ minWidth: 79 }}
                    value={item.unit ?? d.unit}
                    options={d.compatible_units.map((value) => ({ value, label: value }))}
                    onChange={(unit) => change({ unit })}
                  />
                )}
              </Space.Compact>
            </div>
          );
        })}
      </div>
      {editing && (
        <Modal
          title={editing.field.name + " · сведения о значении"}
          open
          cancelText="Отмена"
          okText="Применить"
          onCancel={() => setEditing(undefined)}
          onOk={() => {
            onChange({ ...specs, [editing.field.code]: editing.item });
            setEditing(undefined);
          }}
        >
          <Space direction="vertical" style={{ width: "100%" }}>
            <label>
              Источник
              <Input
                placeholder="Например, паспорт производителя"
                maxLength={255}
                value={editing.item.source}
                onChange={(e) =>
                  setEditing({ ...editing, item: { ...editing.item, source: e.target.value } })
                }
              />
            </label>
            <label>
              Условия измерения
              <Input
                maxLength={255}
                placeholder="Например, 25 °C, 1 кГц"
                value={editing.item.conditions}
                onChange={(e) =>
                  setEditing({ ...editing, item: { ...editing.item, conditions: e.target.value } })
                }
              />
            </label>
            <label>
              Достоверность, %{" "}
              <InputNumber
                min={0}
                max={100}
                precision={0}
                value={editing.item.confidence}
                onChange={(confidence) =>
                  setEditing({ ...editing, item: { ...editing.item, confidence } })
                }
              />
            </label>
            <Typography.Text type="secondary">
              Сведения сохраняются вместе со значением при сохранении карточки.
            </Typography.Text>
          </Space>
        </Modal>
      )}
      <RoleGate permission={PERM_CHANGE_PART}>
        <Space.Compact block style={{ marginTop: 16 }}>
          <Input
            placeholder="Новый параметр для категории"
            value={custom}
            maxLength={120}
            onChange={(e) => setCustom(e.target.value)}
            onPressEnter={(e) => {
              e.preventDefault();
              void add();
            }}
          />
          <Button onClick={add} loading={register.isPending} disabled={!custom.trim()}>
            Добавить поле
          </Button>
        </Space.Compact>
      </RoleGate>
    </>
  );
}
