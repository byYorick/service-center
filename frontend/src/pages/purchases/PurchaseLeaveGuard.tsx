import { Modal } from "antd";
import { useBeforeUnload, useBlocker } from "react-router-dom";
import type { RefObject } from "react";

export function PurchaseLeaveGuard({
  dirty,
  leaving,
}: {
  dirty: boolean;
  leaving: RefObject<boolean>;
}) {
  const block = () => dirty && !leaving.current;
  const blocker = useBlocker(({ nextLocation }) => nextLocation.pathname !== "/login" && block());
  useBeforeUnload((event) => {
    if (block()) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  return (
    <Modal
      open={blocker.state === "blocked"}
      title="Выйти из закупки?"
      cancelText="Остаться"
      okText="Выйти без сохранения"
      okButtonProps={{ danger: true }}
      onCancel={() => blocker.reset?.()}
      onOk={() => blocker.proceed?.()}
    >
      Изменения в закупке не сохранены. При выходе они будут потеряны.
    </Modal>
  );
}
