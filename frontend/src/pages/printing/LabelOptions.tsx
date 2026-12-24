import { Col, Row, Select, Typography } from "antd";
import type { PrinterSettings } from "@/api/types";

export type Options = PrinterSettings["options"];

export function LabelOptions({
  value,
  onChange,
  disabled,
}: {
  value: Options;
  onChange: (value: Options) => void;
  disabled: boolean;
}) {
  return (
    <Row gutter={[12, 8]}>
      <Col xs={24} sm={10}>
        <Typography.Text>Режим печати</Typography.Text>
        <Select<Options["mode"]>
          aria-label="Режим печати"
          style={{ width: "100%" }}
          disabled={disabled}
          value={value.mode}
          onChange={(mode) => onChange({ ...value, mode })}
          options={[
            { value: "printer", label: "Как на принтере" },
            { value: "direct", label: "Термопечать" },
            { value: "transfer", label: "Термотрансфер" },
          ]}
        />
      </Col>
      <Col xs={14} sm={8}>
        <Typography.Text>Скорость</Typography.Text>
        <Select
          aria-label="Скорость печати"
          style={{ width: "100%" }}
          disabled={disabled}
          value={value.speed}
          onChange={(speed) => onChange({ ...value, speed })}
          options={[2, 3, 4].map((speed) => ({ value: speed, label: speed + " дюйм/с" }))}
        />
      </Col>
      <Col xs={10} sm={6}>
        <Typography.Text>Плотность</Typography.Text>
        <Select
          aria-label="Плотность печати"
          style={{ width: "100%" }}
          disabled={disabled}
          value={value.density}
          onChange={(density) => onChange({ ...value, density })}
          options={Array.from({ length: 16 }, (_, i) => ({ value: i, label: String(i) }))}
        />
      </Col>
      <Col span={24}>
        <Typography.Text type="secondary">
          {
            {
              printer: "Принтер использует свой текущий режим.",
              direct: "Используйте термоэтикетки без красящей ленты.",
              transfer: "Установите красящую ленту (риббон).",
            }[value.mode]
          }{" "}
          Чем выше плотность, тем темнее отпечаток.
        </Typography.Text>
      </Col>
    </Row>
  );
}
