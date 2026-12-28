import { Button, Descriptions, Popconfirm, Space, Typography } from "antd";
import type { ParameterDefinition, ParameterValue } from "@/api/hooks/useComponents";
import { valueLabel } from "./parameterValue";

function sourceLabel(value: ParameterValue) {
  return [value.source, value.conditions, value.confidence === null ? "" : `${value.confidence}%`]
    .filter(Boolean)
    .join(" · ");
}

export function ComponentSpecs({
  definitions,
  parameters,
  editable,
  onEdit,
  onRemove,
}: {
  definitions: ParameterDefinition[];
  parameters: ParameterValue[];
  editable: boolean;
  onEdit: (definition: ParameterDefinition) => void;
  onRemove: (code: string) => void;
}) {
  const values = new Map(parameters.map((item) => [item.definition.code, item]));
  const known = new Set(definitions.map((item) => item.code));
  const rows = [
    ...definitions,
    ...parameters.filter((item) => !known.has(item.definition.code)).map((item) => item.definition),
  ];
  if (rows.length === 0) {
    return <Typography.Text type="secondary">Характеристики отсутствуют</Typography.Text>;
  }
  return (
    <Descriptions
      size="small"
      title="Характеристики"
      column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }}
    >
      {rows.map((definition) => {
        const value = values.get(definition.code);
        const source = value ? sourceLabel(value) : "";
        return (
          <Descriptions.Item key={definition.code} label={definition.name}>
            <Space size={4} wrap>
              {editable ? (
                <Button
                  type="link"
                  size="small"
                  style={{ padding: 0, height: "auto" }}
                  onClick={() => onEdit(definition)}
                >
                  {value ? valueLabel(value) : "Не указано"}
                </Button>
              ) : (
                <span>{value ? valueLabel(value) : "Не указано"}</span>
              )}
              {editable && value && (
                <Popconfirm
                  title={"Удалить значение «" + definition.name + "»?"}
                  description="Источник и условия также будут удалены из этой карточки."
                  okText="Удалить"
                  cancelText="Отмена"
                  onConfirm={() => onRemove(definition.code)}
                >
                  <Button
                    size="small"
                    type="text"
                    danger
                    aria-label={"Удалить · " + definition.name}
                  >
                    ×
                  </Button>
                </Popconfirm>
              )}
            </Space>
            {source && (
              <div>
                <Typography.Text type="secondary">{source}</Typography.Text>
              </div>
            )}
          </Descriptions.Item>
        );
      })}
    </Descriptions>
  );
}
