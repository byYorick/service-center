import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  OrderPayment,
  OrderPaymentMutationResult,
  OrderPaymentWrite,
  OrderRefundWrite,
  PaginatedOrderPaymentList,
} from "../types";

async function invalidateOrderPayments(
  queryClient: ReturnType<typeof useQueryClient>,
  orderId: number,
) {
  await queryClient.invalidateQueries({ queryKey: keys.orders.detail(orderId) });
  await queryClient.invalidateQueries({ queryKey: keys.orders.lists });
  await queryClient.invalidateQueries({ queryKey: keys.orders.boards });
  await queryClient.invalidateQueries({ queryKey: keys.orders.paymentsAll(orderId) });
  await queryClient.invalidateQueries({ queryKey: keys.cash.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
}

export function useOrderPayments(orderId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.orders.payments(orderId ?? 0, params),
    enabled: Boolean(orderId),
    queryFn: async (): Promise<OrderPayment[]> => {
      const { data } = await apiClient.get<OrderPayment[] | PaginatedOrderPaymentList>(
        `/orders/${orderId}/payments/`,
        { params: toSearchParams(params) },
      );
      if (Array.isArray(data)) {
        return data;
      }
      return data.results;
    },
  });
}

export function usePayOrder(orderId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderPaymentWrite) => {
      const { data } = await post<OrderPaymentMutationResult>(
        `/orders/${orderId}/payments/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderPayments(queryClient, orderId);
    },
  });
}

/** Оплата произвольного заказа (окно выдачи — несколько готовых). */
export function usePayAnyOrder() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ orderId, ...payload }: OrderPaymentWrite & { orderId: number }) => {
      const { data } = await post<OrderPaymentMutationResult>(
        `/orders/${orderId}/payments/`,
        payload,
      );
      return data;
    },
    onSuccess: async (_data, variables) => {
      await invalidateOrderPayments(queryClient, variables.orderId);
    },
  });
}

export function useRefundOrder(orderId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderRefundWrite) => {
      const { data } = await post<OrderPaymentMutationResult>(
        `/orders/${orderId}/refund/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderPayments(queryClient, orderId);
    },
  });
}
