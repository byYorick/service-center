import { Series } from "./Series";
import { Alert, Button, Modal, Space, Spin } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Purchase } from "@/api/types";
import { usePart } from "@/api/hooks/useParts";
import { useComponent } from "@/api/hooks/useComponents";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { LabelEditor } from "../parts/LabelEditor";

function CellLabel({ id, close }: { id: number; close: () => void }) {
  const part = usePart(id);
  const component = useComponent(id, false);
  if (part.isError || component.isError)
    return (
      <Alert
        showIcon
        type="error"
        message="Не удалось загрузить параметры для этикетки."
        closable
        onClose={close}
      />
    );
  if (!component.data || !part.data) return <Spin />;
  return <LabelEditor part={part.data} detail={component.data} onClose={close} />;
}

export function PurchaseLabels({ purchase, close }: { purchase: Purchase; close: () => void }) {
  const [busy, setBusy] = useState(false);
  const [part, setPart] = useState<number>();
  const items = purchase.items.filter((item) => item.lot != null);
  return (
    <Modal
      title="Этикетки закупки"
      open
      width={720}
      onCancel={close}
      footer={null}
      closable={!busy}
      maskClosable={!busy}
      keyboard={!busy}
    >
      <Series purchase={purchase} busy={busy} setBusy={setBusy} />
      <p>Штрихкод определяет партию. Текстовая этикетка карточки служит подсказкой для хранения.</p>
      <div style={{ maxHeight: "50vh", overflowY: "auto" }}>
        {!busy &&
          items.map((item) => (
            <div
              key={item.id}
              style={{ paddingBlock: 12, borderTop: "1px solid #e8ebee", overflowWrap: "anywhere" }}
            >
              <strong>
                {item.part_article} · {item.part_name}
              </strong>
              <div style={{ marginTop: 8 }}>
                <Space wrap>
                  <Link to={"/stock/lots/" + item.lot}>Партия №{item.lot}</Link>
                  <PrintLabelButton
                    template="lot"
                    objectId={item.lot!}
                    label="Этикетка партии"
                    size="small"
                  />
                  <Button size="small" onClick={() => setPart(item.part)}>
                    Этикетка ячейки
                  </Button>
                </Space>
              </div>
            </div>
          ))}
      </div>
      {part && <CellLabel key={part} id={part} close={() => setPart(undefined)} />}
    </Modal>
  );
}
