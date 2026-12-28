import { useEffect, useState } from "react";
import { useOrder } from "@/api/hooks/useOrders";
import { lastRepair, rememberRepair } from "@/shared/lastRepair";
import { OrderLink } from "./OrderLink";

export function ContinueRepair({ user }: { user: number }) {
  const [saved] = useState(() => lastRepair(user));
  const query = useOrder(saved?.id, true);
  const order = query.data;
  const fresh = query.isFetchedAfterMount && !query.isFetching;
  const valid =
    order && !query.isError && !order.closed_at && order.technician === saved?.technician;
  useEffect(() => {
    if (saved && fresh && !valid && lastRepair(user)?.id === saved.id) rememberRepair(null);
  }, [saved, fresh, valid, user]);
  if (!fresh || !valid || !saved) return null;
  const params = new URLSearchParams({ tab: saved.tab });
  if (saved.stage) params.set("stage", saved.stage);
  return (
    <OrderLink to={`/orders/${order.id}?${params}`}>Продолжить ремонт · {order.number}</OrderLink>
  );
}
