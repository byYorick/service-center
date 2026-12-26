import { Button, Dropdown, Select, Grid, type TabsProps } from "antd";
import { DownOutlined } from "@ant-design/icons";

export function OrderSectionBar({
  items,
  value,
  onChange,
}: {
  items: NonNullable<TabsProps["items"]>;
  value: string;
  onChange: (key: string) => void;
}) {
  const screens = Grid.useBreakpoint();
  if (!screens.md)
    return (
      <Select
        aria-label="Раздел заказа"
        value={value}
        options={items.map(({ key, label }) => ({ value: key, label }))}
        onChange={onChange}
        style={{ width: "100%", marginBottom: 12 }}
      />
    );
  const primary = ["overview", "diagnostics", "work"];
  const pinned = [...primary, primary.includes(value) ? "attachments" : value];
  const visible = pinned.map((key) => items.find((item) => item.key === key)!);
  const more = items.filter((item) => !pinned.includes(item.key));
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
