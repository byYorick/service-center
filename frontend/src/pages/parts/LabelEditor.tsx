import { Button, Checkbox, Col, Input, Modal, Row, Select, Space, Typography } from "antd";
import { useState } from "react";
import { PartLabelPrintDialog } from "./PartLabelPrintDialog";
import type { components } from "@/api/generated/schema";
import { usePartCategories } from "@/api/hooks/usePartCategories";
import type { Part, PartLabelLine } from "@/api/types";
import { notification } from "@/shared/feedback";
import { valueLabel } from "./parameterValue";
import "./LabelEditor.css";

type Line = { field: string; size: PartLabelLine["size"]; bold: boolean; override?: string };
const defaults: Line[] = [
  { field: "cell", size: 40, bold: true },
  { field: "name", size: 30, bold: true },
  { field: "specs", size: 28, bold: false },
  { field: "article", size: 26, bold: false },
];
const sizes: PartLabelLine["size"][] = [22, 26, 28, 30, 34, 40];
function loadLayout(key: string): Line[] {
  try {
    const rows = JSON.parse(localStorage.getItem(key) ?? "null");
    if (
      Array.isArray(rows) &&
      rows.length === 4 &&
      rows.every(
        (row) =>
          typeof row.field === "string" &&
          sizes.includes(row.size) &&
          typeof row.bold === "boolean",
      )
    )
      return rows;
  } catch {
    return defaults;
  }
  return defaults;
}

function widthOf(text: string, line: Line) {
  const ctx = document.createElement("canvas").getContext("2d");
  if (!ctx) return text.length * line.size * 0.58;
  ctx.font = (line.bold ? "bold " : "") + line.size + "px Arial";
  return ctx.measureText(text).width;
}

type Detail = components["schemas"]["ComponentDetail"];
export function LabelEditor({
  part,
  detail,
  onClose,
}: {
  part: Part;
  detail: Detail;
  onClose: () => void;
}) {
  const key = "service-center.label.v1." + (part.category_id ?? "other");
  const [editing, setEditing] = useState(false);
  const [copies, setCopies] = useState("1");
  const [lines, setLines] = useState(() => loadLayout(key));
  const [address, setAddress] = useState(detail.storage_locations[0]?.code ?? "");
  const categories = usePartCategories({ page_size: 200 });
  const template = categories.data?.results.find((c) => c.id === part.category_id)?.template ?? [];
  const rank = (code: string) => (template.includes(code) ? template.indexOf(code) : 1000);
  const specs = [...detail.parameters]
    .filter((v) => v.number != null || v.text || v.boolean != null)
    .sort((a, b) => rank(a.definition.code) - rank(b.definition.code));
  const fields = [
    { value: "cell", label: "Ячейка", text: address },
    { value: "name", label: "Наименование", text: part.name },
    {
      value: "specs",
      label: "Характеристики",
      text: specs.slice(0, 3).map(valueLabel).join(" · "),
    },
    { value: "article", label: "Артикул", text: part.article },
    {
      value: "mpn",
      label: "MPN и корпус",
      text: [detail.mpn, detail.package].filter(Boolean).join(" · "),
    },
    { value: "mark", label: "Маркировка", text: detail.markings.join(" · ") },
    ...specs.map((v) => ({
      value: "param." + v.definition.code,
      label: v.definition.name,
      text: valueLabel(v),
    })),
    { value: "custom", label: "Свой текст", text: "" },
    { value: "none", label: "Не печатать", text: "" },
  ];
  const rendered = lines.map((line) => {
    const text =
      line.field === "none"
        ? ""
        : (line.override ?? fields.find((f) => f.value === line.field)?.text ?? "").trim();
    return { ...line, text, width: widthOf(text, line) };
  });
  const visible = rendered.filter((l) => l.text);
  const label = (
    <svg
      role="img"
      aria-label="Макет этикетки"
      viewBox="0 0 300 200"
      xmlns="http://www.w3.org/2000/svg"
      width="30mm"
      height="20mm"
    >
      <rect width="300" height="200" fill="white" />
      {visible.map((line, index) => (
        <text
          key={index}
          fontFamily="Arial, sans-serif"
          fontSize={line.size}
          fontWeight={line.bold ? "bold" : "normal"}
          x="150"
          y={10 + ((index + 0.5) * 180) / visible.length + line.size * 0.32}
          textAnchor="middle"
          fill="black"
          textLength={line.width > 274 ? 274 : undefined}
          lengthAdjust="spacingAndGlyphs"
        >
          {line.text}
        </text>
      ))}
    </svg>
  );
  function patch(index: number, change: Partial<Line>) {
    setLines(lines.map((line, i) => (i === index ? { ...line, ...change } : line)));
  }
  function save() {
    try {
      localStorage.setItem(
        key,
        JSON.stringify(lines.map(({ field, size, bold }) => ({ field, size, bold }))),
      );
      notification.success({ message: "Оформление сохранено для категории в этом браузере" });
    } catch {
      notification.error({ message: "Браузер запретил сохранение шаблона" });
    }
  }
  const addressField = detail.storage_locations.length > 0 && (
    <Select
      style={{ width: "100%" }}
      aria-label="Адрес ячейки"
      placeholder="Выбрать адрес"
      value={detail.storage_locations.find((l) => l.code === address)?.id}
      options={detail.storage_locations.map((l) => ({
        value: l.id,
        label: l.warehouse_name + " / " + l.code,
      }))}
      onChange={(id) => {
        setAddress(detail.storage_locations.find((l) => l.id === id)?.code ?? "");
        setLines(lines.map((l) => (l.field === "cell" ? { ...l, override: undefined } : l)));
      }}
    />
  );
  if (!editing)
    return (
      <PartLabelPrintDialog
        part={part}
        lines={visible.map(({ text, size, bold }) => ({ text, size, bold }))}
        addressField={addressField}
        onEdit={() => setEditing(true)}
        onClose={onClose}
        copies={copies}
        setCopies={setCopies}
      />
    );
  return (
    <Modal
      title="Редактор этикетки · 30 × 20 мм"
      open
      centered
      width={820}
      onCancel={() => setEditing(false)}
      styles={{ body: { maxHeight: "calc(100dvh - 180px)", overflowY: "auto" } }}
      footer={
        <Space wrap>
          <Button onClick={() => setLines(defaults)}>Сбросить</Button>
          <Button onClick={save}>Сохранить шаблон</Button>
          <Button type="primary" disabled={!visible.length} onClick={() => setEditing(false)}>
            К печати
          </Button>
        </Space>
      }
    >
      <Row gutter={[20, 16]}>
        <Col xs={24} md={10}>
          <div className="label-preview">{label}</div>
          <Typography.Paragraph type="secondary">
            Перед отправкой проверьте итоговый вид в окне «Печать этикетки».
          </Typography.Paragraph>
          {visible.some((l) => l.width > 440) && (
            <Typography.Paragraph type="warning">
              Длинная строка сжата. Сократите её для удобства чтения.
            </Typography.Paragraph>
          )}
          {addressField}
          <Typography.Paragraph style={{ marginTop: 16 }}>
            Шаблон запоминает поля, порядок, размер и жирность. Правка текста действует только для
            этой печати.
          </Typography.Paragraph>
        </Col>
        <Col xs={24} md={14}>
          {rendered.map((line, i) => (
            <div className="label-line" key={i}>
              <div className="label-controls">
                <Select
                  aria-label={"Поле " + (i + 1)}
                  value={fields.some((f) => f.value === line.field) ? line.field : undefined}
                  placeholder="Нет значения"
                  options={fields}
                  onChange={(field) => patch(i, { field, override: undefined })}
                />
                <Select
                  aria-label={"Размер " + (i + 1)}
                  value={line.size}
                  options={sizes.map((value) => ({
                    value,
                    label: (value / 10).toLocaleString("ru-RU") + " мм",
                  }))}
                  onChange={(size) => patch(i, { size })}
                />
                <Checkbox
                  aria-label={"Жирный " + (i + 1)}
                  checked={line.bold}
                  onChange={(e) => patch(i, { bold: e.target.checked })}
                >
                  <b>Ж</b>
                </Checkbox>
              </div>
              <Input
                aria-label={"Строка " + (i + 1)}
                maxLength={255}
                placeholder={line.field === "cell" ? "Номер ячейки" : "Текст строки"}
                disabled={line.field === "none"}
                value={line.override ?? line.text}
                onChange={(e) => patch(i, { override: e.target.value })}
              />
            </div>
          ))}
        </Col>
      </Row>
    </Modal>
  );
}
