import { Button, Flex, Select, Grid, type TabsProps } from "antd";

export function OrderSectionBar({
  items,
  value,
  onChange,
}: {
  items: NonNullable<TabsProps["items"]>;
  value: string;
  onChange: (key: string) => void;
}) {
  const compact = !Grid.useBreakpoint().md;
  if (compact)
    return (
      <Select
        aria-label="Раздел заказа"
        value={value}
        options={items.map(({ key, label }) => ({ value: key, label }))}
        onChange={(key) => onChange(key)}
        style={{ width: "100%", marginBottom: 12 }}
      />
    );
  return (
    <Flex role="tablist" aria-label="Разделы заказа" wrap gap={4} style={{ marginBottom: 12 }}>
      {items.map(({ key, label }, index) => (
        <Button
          key={key}
          role="tab"
          id={"order-sections-tab-" + key}
          aria-controls={"order-sections-panel-" + key}
          aria-selected={value === key}
          tabIndex={value === key ? 0 : -1}
          type={value === key ? "primary" : "text"}
          onClick={() => onChange(key)}
          onKeyDown={(event) => {
            const targets: Record<string, number> = {
              ArrowLeft: (index + items.length - 1) % items.length,
              ArrowRight: (index + 1) % items.length,
              Home: 0,
              End: items.length - 1,
            };
            const next = targets[event.key];
            if (next === undefined) return;
            event.preventDefault();
            const target = items[next].key;
            document.getElementById("order-sections-tab-" + target)?.focus();
            onChange(target);
          }}
        >
          {label}
        </Button>
      ))}
    </Flex>
  );
}
