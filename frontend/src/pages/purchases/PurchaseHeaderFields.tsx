import { Alert, Button, Form, Input } from "antd";
import { PlusOutlined, DownOutlined, UpOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Purchase, Supplier } from "@/api/types";
import { EntitySelect, type EntityOption } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { modal } from "@/shared/feedback";
import { PURCHASE_STATUS_LABELS } from "@/shared/labels";
import { PERM_ADD_SUPPLIER } from "@/shared/permissions";
import { SupplierDialog } from "../suppliers/SupplierDialog";
import type { useInvoiceCheck } from "./useInvoiceCheck";
import "./PurchaseHeaderFields.css";

type SupplierProps = {
  id?: string;
  value?: number | null;
  onChange?: (value: number | null) => void;
  hasLines: boolean;
  original?: Purchase;
};

function PurchaseSupplierSelect({ id, value, onChange, hasLines, original }: SupplierProps) {
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<EntityOption>();
  const current =
    chosen && chosen.value === value
      ? chosen
      : original && original.supplier === value
        ? { value: original.supplier, label: original.supplier_name }
        : undefined;

  function change(next: number | null, option?: EntityOption, created = false) {
    if (value === next) return;
    function apply() {
      setChosen(option);
      onChange?.(next);
    }
    if (!value || !hasLines) {
      apply();
      return;
    }
    modal.confirm({
      title: next ? "Сменить поставщика?" : "Очистить поле поставщика?",
      content: (
        <div style={{ overflowWrap: "anywhere" }}>
          {option && (
            <p>
              Новый поставщик — <strong>{option.label}</strong>.
            </p>
          )}
          Позиции, количество и цены сохранятся. Проверьте цены по накладной.
          {created && <p>Карточка поставщика уже сохранена в справочнике.</p>}
        </div>
      ),
      okText: next ? "Сменить" : "Очистить",
      cancelText: "Оставить прежнего",
      onOk: apply,
    });
  }

  function selectSupplier(item: Supplier, created = false) {
    change(
      item.id,
      { value: item.id, label: item.phone ? item.name + " (" + item.phone + ")" : item.name },
      created,
    );
  }
  return (
    <div className="purchase-supplier">
      <div style={{ minWidth: 0, flex: 1 }}>
        <EntitySelect
          id={id}
          entity="supplier"
          value={value}
          onChange={change}
          extraOptions={current ? [current] : undefined}
        />
      </div>
      <RoleGate permission={PERM_ADD_SUPPLIER}>
        <Button
          icon={<PlusOutlined />}
          aria-label="Добавить поставщика"
          title="Добавить поставщика"
          onClick={() => setOpen(true)}
        />
      </RoleGate>
      {open && (
        <SupplierDialog
          onClose={() => setOpen(false)}
          onChoose={selectSupplier}
          onCreated={(supplier) => selectSupplier(supplier, true)}
        />
      )}
    </div>
  );
}

type HeaderProps = Pick<SupplierProps, "hasLines" | "original"> & {
  invoice: ReturnType<typeof useInvoiceCheck>;
};

export function PurchaseHeaderFields({ invoice, hasLines, original }: HeaderProps) {
  const [expanded, setExpanded] = useState(Boolean(original?.comment));
  const comment = Form.useWatch("comment");
  return (
    <div className="purchase-header">
      <div className="purchase-header-grid">
        <Form.Item
          name="supplier"
          label="Поставщик"
          rules={[{ required: true, message: "Укажите поставщика" }]}
        >
          <PurchaseSupplierSelect hasLines={hasLines} original={original} />
        </Form.Item>
        <Form.Item name="date" label="Дата">
          <Input type="date" />
        </Form.Item>
        <Form.Item name="document_number" label="Номер документа поставщика">
          <Input maxLength={64} allowClear placeholder="Необязательно" />
        </Form.Item>
      </div>
      <div className="purchase-header-more">
        <Button
          type="link"
          size="small"
          aria-expanded={expanded}
          icon={expanded ? <UpOutlined aria-hidden="true" /> : <DownOutlined aria-hidden="true" />}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded
            ? "Свернуть комментарий"
            : comment?.trim()
              ? "Показать комментарий"
              : "Добавить комментарий"}
        </Button>
        {invoice.checking && <span role="status">Проверяем номер…</span>}
      </div>
      <Form.Item hidden={!expanded} name="comment" label="Комментарий">
        <Input.TextArea autoSize={{ minRows: 2, maxRows: 5 }} />
      </Form.Item>
      {invoice.failed && (
        <Alert
          showIcon
          type="warning"
          message="Не удалось проверить номер документа. Сохранение доступно."
        />
      )}
      {invoice.count > 0 && (
        <Alert
          showIcon
          type="warning"
          message="У этого поставщика уже есть документ с таким номером"
          description={
            <div className="purchase-invoice-links">
              {invoice.matches.map((match) => (
                <Link
                  key={match.id}
                  to={"/purchases/" + match.id}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Закупка №{match.id} от {dayjs(match.date).format("DD.MM.YYYY")} ·{" "}
                  {PURCHASE_STATUS_LABELS[match.status]}
                </Link>
              ))}
              {invoice.count > invoice.matches.length && (
                <span>
                  Показаны последние {invoice.matches.length} из {invoice.count}.
                </span>
              )}
              <span>Сверьте накладную. Если это другая закупка, её можно сохранить.</span>
            </div>
          }
        />
      )}
    </div>
  );
}
