import { useQueries } from "@tanstack/react-query";
import { fetchOrder } from "@/api/hooks/useOrders";
import { keys } from "@/api/keys";
import type { OrderListItem, RepairOrder } from "@/api/types";

function matches(order: RepairOrder, row: OrderListItem) {
  return (
    order.status === "ready" &&
    order.client === row.client &&
    order.total === row.total &&
    order.debt === row.debt &&
    order.device_label === row.device_label
  );
}
export function useIssueDetails(rows: OrderListItem[]) {
  const details = useQueries({
    queries: rows.map((row) => ({
      queryKey: keys.orders.detail(row.id),
      queryFn: () => fetchOrder(row.id),
      retry: false,
      refetchOnMount: "always" as const,
    })),
  });
  const mismatch = details.some(
    (q, i) => q.isSuccess && !q.isFetching && !matches(q.data, rows[i]),
  );
  const canIssue = details.every(
    (q, i) =>
      q.isSuccess &&
      !q.isFetching &&
      matches(q.data, rows[i]) &&
      (!q.data.navigation.blocked.issued || q.data.navigation.can_issue_with_debt),
  );
  async function verify() {
    const current = await Promise.all(details.map((q) => q.refetch()));
    return current.every(
      (q, i) =>
        q.isSuccess &&
        matches(q.data, rows[i]) &&
        q.data.device_serial_number === details[i].data?.device_serial_number &&
        q.data.completeness === details[i].data?.completeness &&
        (!q.data.navigation.blocked.issued || q.data.navigation.can_issue_with_debt),
    );
  }
  return { details, canIssue, verify, mismatch };
}
