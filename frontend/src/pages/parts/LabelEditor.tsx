import {
  Button,
  Checkbox,
  Input,
  Modal,
  Segmented,
  Select,
  Space,
  Typography,
  Spin,
  Alert,
} from "antd";
import {
  ArrowUpOutlined,
  ArrowDownOutlined,
  AlignLeftOutlined,
  AlignCenterOutlined,
  AlignRightOutlined,
  ZoomInOutlined,
  ZoomOutOutlined,
} from "@ant-design/icons";
import { usePartLabelImage } from "@/api/hooks/usePrinting";
import { useState } from "react";
import { PartLabelPrintDialog } from "./PartLabelPrintDialog";
import type { components } from "@/api/generated/schema";
import { useLayouts } from "./useLayouts";
import { useAuth } from "@/auth/useAuth";
import { apiClient } from "@/api/client";
import { getApiErrorDetail } from "@/api/errors";
import type { Part, PartLabelLine, PartLabelPrint } from "@/api/types";
import { notification } from "@/shared/feedback";
import { valueLabel } from "./parameterValue";
import "./LabelEditor.css";

type Line = Omit<PartLabelLine, "text"> & { field: string; override?: string };
type Media = PartLabelPrint["media"];
const formats: Media[] = ["30x20", "20x20", "15x15"];
function savedMedia(key: string): Media {
  try {
    return formats.find((m) => m === localStorage.getItem(key + ".media")) ?? "30x20";
  } catch {
    return "30x20";
  }
}
function Paper({ partId, lines, media }: { partId: number; lines: PartLabelLine[]; media: Media }) {
  const preview = usePartLabelImage(partId, lines, media, true);
  const [zoom, setZoom] = useState(100);
  const [w, h] = media.split("x").map(Number);
  return (
    <section className="paper-panel">
      <div className="paper-toolbar">
        <b>Макет</b>
        <Space size={4}>
          <Button
            size="small"
            aria-label="Уменьшить"
            icon={<ZoomOutOutlined />}
            onClick={() => setZoom(zoom - 25)}
            disabled={zoom <= 50}
          />
          <Button size="small" type="text" title="Сбросить масштаб" onClick={() => setZoom(100)}>
            {zoom}%
          </Button>
          <Button
            size="small"
            aria-label="Увеличить"
            icon={<ZoomInOutlined />}
            onClick={() => setZoom(zoom + 25)}
            disabled={zoom >= 200}
          />
        </Space>
      </div>
      <div className="paper-grid">
        <div className="paper-stage" style={{ width: Math.round((w * 8 * zoom) / 100) + 48 }}>
          <div className="paper-sheet" style={{ aspectRatio: w + "/" + h }}>
            <span className="paper-width">{w} мм</span>
            <span className="paper-height">{h} мм</span>
            {!lines.length ? (
              "Нет текста"
            ) : preview.isError ? (
              <Button size="small" onClick={() => void preview.refetch()}>
                Повторить
              </Button>
            ) : preview.data ? (
              <img alt="Макет этикетки" src={"data:image/png;base64," + preview.data.png} />
            ) : (
              <Spin />
            )}
          </div>
        </div>
      </div>
      <div className="paper-toolbar">
        <Typography.Text type="secondary">
          {w * 8} × {h * 8} точек
        </Typography.Text>
        <Typography.Text type="secondary">203 dpi</Typography.Text>
      </div>
    </section>
  );
}
const defaultsByMedia: Record<Media, Line[]> = {
  "30x20": [
    { field: "cell", size: 40, bold: true },
    { field: "name", size: 30, bold: true },
    { field: "specs", size: 28, bold: false },
    { field: "article", size: 26, bold: false },
  ],
  "20x20": [
    { field: "cell", size: 34, bold: true },
    { field: "name", size: 26, bold: true },
    { field: "specs", size: 22, bold: false },
    { field: "article", size: 22, bold: false },
  ],
  "15x15": [
    { field: "cell", size: 28, bold: true },
    { field: "name", size: 22, bold: true },
    { field: "specs", size: 22, bold: false },
    { field: "article", size: 22, bold: false },
  ],
};
const defaults = defaultsByMedia["30x20"];
const sizes: PartLabelLine["size"][] = [22, 26, 28, 30, 34, 40];
function loadLayout(key: string, media: Media): Line[] {
  try {
    const rows = JSON.parse(localStorage.getItem(key) ?? "null");
    if (
      Array.isArray(rows) &&
      rows.length === 4 &&
      rows.every(
        (row) =>
          typeof row.field === "string" &&
          sizes.includes(row.size) &&
          typeof row.bold === "boolean" &&
          (row.align === undefined || ["left", "center", "right"].includes(row.align)),
      )
    )
      return rows;
  } catch {
    return defaultsByMedia[media];
  }
  return defaultsByMedia[media];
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
  const [media, setMedia] = useState(() => savedMedia(key));
  const layoutKey = (m: Media) => (m === "30x20" ? key : key + "." + m);
  const { role } = useAuth();
  const { find, categories, query } = useLayouts();
  const published = find(part.category_id, media, "part");
  const [layouts, setLayouts] = useState<Partial<Record<Media, Line[]>>>({});
  const lines: Line[] = layouts[media] ?? published?.lines ?? loadLayout(layoutKey(media), media);
  async function publish(purpose: "part" | "address") {
    const cell = lines.find((l) => l.field === "cell");
    const source =
      purpose === "part"
        ? lines
        : defaults.map((l, i) => (i === 0 && cell ? cell : { ...l, field: "none" }));
    try {
      await apiClient.put("/labels/layouts/", {
        category: part.category_id,
        media,
        purpose,
        lines: source.map(({ field, size, bold, align }) => ({ field, size, bold, align })),
      });
      await query.refetch();
      notification.success({ message: "Макет опубликован для категории и вложенных категорий" });
    } catch (e) {
      notification.error({ message: getApiErrorDetail(e) });
    }
  }
  function setLines(value: Line[]) {
    setLayouts({ ...layouts, [media]: value });
  }
  const [addressId, setAddressId] = useState(detail.storage_locations[0]?.id);
  const address = detail.storage_locations.find((l) => l.id === addressId)?.code ?? "";
  const formatField = (
    <div className="label-formats">
      <Typography.Text strong>Размер, мм</Typography.Text>
      <Segmented
        aria-label="Размер этикетки"
        value={media}
        onChange={setMedia}
        options={formats.map((value) => ({ value, label: value.replace("x", " × ") }))}
      />
    </div>
  );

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
  const output = visible.map(({ text, size, bold, align }) => ({ text, size, bold, align }));
  function move(i: number, by: number) {
    const changed = [...lines];
    changed.splice(i + by, 0, ...changed.splice(i, 1));
    setLines(changed);
  }
  function patch(index: number, change: Partial<Line>) {
    setLines(lines.map((line, i) => (i === index ? { ...line, ...change } : line)));
  }
  function save() {
    try {
      localStorage.setItem(
        layoutKey(media),
        JSON.stringify(lines.map(({ field, size, bold, align }) => ({ field, size, bold, align }))),
      );
      localStorage.setItem(key + ".media", media);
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
      value={addressId}
      options={detail.storage_locations.map((l) => ({
        value: l.id,
        label: l.warehouse_name + " / " + l.code,
      }))}
      onChange={(id) => {
        setAddressId(id);
        setLayouts(
          Object.fromEntries(
            formats.map((m) => [
              m,
              layouts[m]?.map((l) => (l.field === "cell" ? { ...l, override: undefined } : l)),
            ]),
          ) as Record<Media, Line[]>,
        );
      }}
    />
  );
  if (!editing)
    return (
      <PartLabelPrintDialog
        part={part}
        lines={output}
        media={media}
        formatField={formatField}
        key={media}
        addressField={addressField}
        onEdit={() => setEditing(true)}
        onClose={onClose}
        copies={copies}
        setCopies={setCopies}
      />
    );
  return (
    <Modal
      title="Редактор этикетки"
      open
      centered
      width={960}
      onCancel={() => setEditing(false)}
      styles={{ body: { maxHeight: "calc(100dvh - 180px)", overflowY: "auto" } }}
      footer={
        <Space wrap>
          <Button onClick={() => setLines(defaultsByMedia[media])}>Сбросить</Button>
          <Button onClick={save}>Сохранить шаблон</Button>
          <Button onClick={() => setLines(loadLayout(layoutKey(media), media))}>Мой шаблон</Button>
          {published && <Button onClick={() => setLines(published.lines)}>Общий шаблон</Button>}
          {role === "admin" && part.category_id && (
            <>
              <Button onClick={() => publish("part")}>Опубликовать для категории</Button>
              <Button
                disabled={!lines.some((l) => l.field === "cell")}
                onClick={() => publish("address")}
              >
                Опубликовать строку адреса
              </Button>
            </>
          )}

          <Button type="primary" disabled={!visible.length} onClick={() => setEditing(false)}>
            К печати
          </Button>
        </Space>
      }
    >
      {formatField}
      <div className="label-workspace">
        <div className="label-left">
          <Paper partId={part.id} lines={output} media={media} />
          {addressField && (
            <div>
              <div className="label-caption">Адрес ячейки</div>
              {addressField}
            </div>
          )}
          {visible.some((l) => l.width > (Number(media.split("x")[0]) - 2) * 8) && (
            <Alert
              type="info"
              showIcon
              message="Длинный текст переносится на следующую строку, чтобы остаться читаемым."
            />
          )}
          <Typography.Text type="secondary">
            {query.isError && "Общие шаблоны недоступны. "}Шаблон сохраняется для категории и
            выбранного размера. Введённый вручную текст действует только для этой печати.
          </Typography.Text>
        </div>
        <div className="label-rows">
          {rendered.map((line, i) => (
            <div className="label-line" key={i}>
              <div className="label-controls">
                <b className="label-index">{i + 1}</b>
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
                <Button
                  aria-label={"Выше " + (i + 1)}
                  size="small"
                  type="text"
                  disabled={!i}
                  icon={<ArrowUpOutlined />}
                  onClick={() => move(i, -1)}
                />
                <Button
                  aria-label={"Ниже " + (i + 1)}
                  size="small"
                  type="text"
                  disabled={i === lines.length - 1}
                  icon={<ArrowDownOutlined />}
                  onClick={() => move(i, 1)}
                />
              </div>
              <div className="label-entry">
                <Input
                  aria-label={"Строка " + (i + 1)}
                  maxLength={255}
                  placeholder={line.field === "cell" ? "Номер ячейки" : "Текст строки"}
                  disabled={line.field === "none"}
                  value={line.override ?? line.text}
                  onChange={(e) => patch(i, { override: e.target.value })}
                />
                <Segmented<NonNullable<Line["align"]>>
                  aria-label={"Выравнивание " + (i + 1)}
                  value={line.align ?? "center"}
                  options={[
                    { value: "left", icon: <AlignLeftOutlined aria-label="Слева" /> },
                    { value: "center", icon: <AlignCenterOutlined aria-label="По центру" /> },
                    { value: "right", icon: <AlignRightOutlined aria-label="Справа" /> },
                  ]}
                  onChange={(align) => patch(i, { align })}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </Modal>
  );
}
