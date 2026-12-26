import { useRef, useState, type Key } from "react";
import type { OrderListItem, PaymentMethod } from "@/api/types";
import { usePayAnyOrder } from "@/api/hooks/usePayments";
import { getApiErrorDetail, isRequestRejected } from "@/api/errors";
import { isPositiveMoney } from "@/shared/money";
import { notification } from "@/shared/feedback";

function fingerprint(rows: OrderListItem[]) {
  return JSON.stringify(
    rows.map(({ id, client, debt, total, status, device_label, client_name }) => [
      id,
      client,
      debt,
      total,
      status,
      device_label,
      client_name,
    ]),
  );
}

export function useIssueBatch(
  rows: OrderListItem[],
  scope: string,
  refresh: () => Promise<OrderListItem[] | undefined>,
) {
  const [selection, setSelection] = useState<{ scope: string; keys: Key[] }>({ scope, keys: [] });
  const selectedKeys = selection.keys;
  const selectedOrders = rows.filter((row) => selectedKeys.includes(row.id));
  const signature = fingerprint(selectedOrders);
  const [signed, setSigned] = useState(signature);
  const [comment, setComment] = useState("");
  const [issuedWithDebt, setIssuedWithDebt] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [results, setResults] = useState<string[]>([]);
  const [unverified, setUnverified] = useState<OrderListItem["id"][]>([]);
  const pendingReview = selectedOrders.find(
    (row) => unverified.includes(row.id) && isPositiveMoney(row.debt),
  );
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const pay = usePayAnyOrder();
  function resetApproval() {
    setIssuedWithDebt(false);
    setComment("");
    setPayOpen(false);
  }
  function setSelectedKeys(keys: Key[]) {
    setSelection({ scope, keys });
    resetApproval();
  }
  // Сброс синхронно до отрисовки кнопок, включая обновления из кеша и переходы назад.
  if (selection.scope !== scope) setSelectedKeys([]);
  if (signed !== signature) {
    setSigned(signature);
    resetApproval();
  }
  async function checked(action: () => Promise<void>) {
    if (lock.current || !selectedOrders.length) return;
    lock.current = true;
    setBusy(true);
    try {
      const latest = await refresh();
      if (
        !latest ||
        fingerprint(latest.filter((row) => selectedKeys.includes(row.id))) !== signature
      ) {
        resetApproval();
        notification.warning({
          message: latest
            ? "Данные изменились. Проверьте выбор заново."
            : "Не удалось загрузить очередь",
        });
        return;
      }
      await action();
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function paySelected(method: PaymentMethod) {
    if (pendingReview) return;
    await checked(async () => {
      const debts = selectedOrders.filter((row) => isPositiveMoney(row.debt));
      const lines = selectedOrders.map(
        (row) =>
          row.number + (isPositiveMoney(row.debt) ? " · Не отправлен" : " · Оплата не нужна"),
      );
      setResults([...lines]);
      for (const row of debts) {
        const index = selectedOrders.indexOf(row);
        try {
          await pay.mutateAsync({
            orderId: row.id,
            amount: row.debt,
            method,
            kind: "final",
            comment: "Оплата при выдаче",
          });
          lines[index] = row.number + " · Оплачен";
        } catch (error) {
          lines[index] =
            row.number +
            " · " +
            (isRequestRejected(error) ? "Отклонён" : "Нужна сверка с журналом оплат") +
            " — " +
            getApiErrorDetail(error);
          if (!isRequestRejected(error)) setUnverified((previous) => [...previous, row.id]);
          await refresh();
          break;
        }
        setResults([...lines]);
      }
      setResults(lines);
      resetApproval();
    });
  }
  return {
    selectedKeys,
    setSelectedKeys,
    selectedOrders,
    comment,
    setComment,
    issuedWithDebt,
    setIssuedWithDebt,
    payOpen,
    setPayOpen,
    results,
    setResults,
    busy,
    pendingReview,
    confirmReview: (id: number) =>
      setUnverified((previous) => previous.filter((value) => value !== id)),
    checked,
    paySelected,
  };
}
