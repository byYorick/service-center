import type { Stage } from "./useOrderFlow";
import { Button, Dropdown, Select, Grid, type TabsProps } from "antd";
import { DownOutlined } from "@ant-design/icons";

const focus: Partial<Record<Stage, string[]>> = {
  diagnostics: ["diagnostics", "attachments", "estimate", "overview"],
  approval: ["approvals", "estimate", "diagnostics", "attachments"],
  estimate: ["estimate", "approvals", "diagnostics", "overview"],
  stock: ["stock", "work", "estimate", "overview"],
  awaiting_parts: ["stock", "work", "estimate", "overview"],
  in_repair: ["work", "stock", "diagnostics", "attachments"],
  quality_check: ["quality", "work", "diagnostics", "attachments"],
  ready: ["handover", "payment", "work", "overview"],
  issued: ["handover", "history", "payment", "overview"],
  declined: ["approvals", "handover", "payment", "overview"],
  irreparable: ["diagnostics", "handover", "payment", "overview"],
};

export function OrderSectionBar({
  stage,
  items,
  value,
  onChange,
}: {
  stage: Stage;
  items: NonNullable<TabsProps["items"]>;
  value: string;
  onChange: (key: string) => void;
}) {
  const screens = Grid.useBreakpoint();
  const primary = focus[stage] ?? ["overview", "diagnostics", "work", "attachments"];
  const pinned = primary.includes(value) ? primary : [...primary.slice(0, 3), value];
  const visible = pinned.map((key) => items.find((item) => item.key === key)!);
  const more = items.filter((item) => !pinned.includes(item.key));
  if (!screens.md)
    return (
      <Select
        aria-label="Раздел заказа"
        value={value}
        options={[...visible, ...more].map(({ key, label }) => ({ value: key, label }))}
        onChange={onChange}
        style={{ width: "100%", marginBottom: 8 }}
      />
    );
  return (
    <div className="repair-sections">
      <div role="tablist" aria-label="Разделы заказа">
        {visible.map(({ key, label }, index) => (
          <button
            key={key}
            type="button"
            role="tab"
            id={"order-sections-tab-" + key}
            aria-controls={"order-sections-panel-" + key}
            aria-selected={value === key}
            tabIndex={value === key ? 0 : -1}
            onClick={() => onChange(key)}
            onKeyDown={(event) => {
              const targets: Record<string, number> = {
                ArrowLeft: (index + visible.length - 1) % visible.length,
                ArrowRight: (index + 1) % visible.length,
                Home: 0,
                End: visible.length - 1,
              };
              const next = targets[event.key];
              if (next === undefined) return;
              event.preventDefault();
              const target = visible[next].key;
              document.getElementById("order-sections-tab-" + target)?.focus();
              onChange(target);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <Dropdown
        trigger={["click"]}
        menu={{
          items: more.map(({ key, label }) => ({ key, label })),
          onClick: ({ key }) => onChange(key),
        }}
      >
        <Button type="text">
          Ещё <DownOutlined aria-hidden="true" />
        </Button>
      </Dropdown>
    </div>
  );
}
