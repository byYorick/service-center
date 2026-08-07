import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  OrderCreateWrite,
  OrderPart,
  OrderPartWrite,
  OrderStatusChange,
  OrderTransitionResult,
  OrderTransitionWrite,
  OrderUpdateWrite,
  OrderWork,
  OrderWorkWrite,
  OpenWarrantyReturnWrite,
  PaginatedRepairOrderList,
  PaginatedStatusChangeList,
  RepairOrder,
} from "../types";

async function invalidateOrder(queryClient: ReturnType<typeof useQueryClient>, id: number) {
  await queryClient.invalidateQueries({ queryKey: keys.orders.all });
  await queryClient.invalidateQueries({ queryKey: keys.orders.detail(id) });
  await queryClient.invalidateQueries({ queryKey: keys.orders.history(id) });
  // Списание в заказ меняет остатки (AR-02 / склад).
  await queryClient.invalidateQueries({ queryKey: keys.stock.all });
  await queryClient.invalidateQueries({ queryKey: keys.lots.all });
}

export function useOrders(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.orders.list(params),
    queryFn: async (): Promise<PaginatedRepairOrderList> => {
      const { data } = await apiClient.get<PaginatedRepairOrderList>("/orders/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useOrder(id: number | undefined) {
  return useQuery({
    queryKey: keys.orders.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<RepairOrder> => {
      const { data } = await apiClient.get<RepairOrder>(`/orders/${id}/`);
      return data;
    },
  });
}

export function useOrderHistory(id: number | undefined) {
  return useQuery({
    queryKey: keys.orders.history(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<OrderStatusChange[]> => {
      const { data } = await apiClient.get<OrderStatusChange[] | PaginatedStatusChangeList>(
        `/orders/${id}/history/`,
      );
      if (Array.isArray(data)) {
        return data;
      }
      return data.results;
    },
  });
}

export function useCreateOrder() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderCreateWrite) => {
      const { data } = await apiClient.post<RepairOrder>("/orders/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.orders.all });
    },
  });
}

export function useUpdateOrder() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: OrderUpdateWrite & { id: number }) => {
      const { data } = await apiClient.patch<RepairOrder>(`/orders/${id}/`, payload);
      return data;
    },
    onSuccess: async (_data, variables) => {
      await invalidateOrder(queryClient, variables.id);
    },
  });
}

export function useTransitionOrder() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: OrderTransitionWrite & { id: number }) => {
      const { data } = await apiClient.post<OrderTransitionResult>(
        `/orders/${id}/transition/`,
        payload,
      );
      return data;
    },
    onSuccess: async (_data, variables) => {
      await invalidateOrder(queryClient, variables.id);
    },
  });
}

export function useOpenWarrantyReturn() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: OpenWarrantyReturnWrite & { id: number }) => {
      const { data } = await apiClient.post<RepairOrder>(
        `/orders/${id}/open-warranty-return/`,
        payload,
      );
      return data;
    },
    onSuccess: async (data, variables) => {
      await invalidateOrder(queryClient, variables.id);
      await queryClient.invalidateQueries({ queryKey: keys.orders.detail(data.id) });
      await queryClient.invalidateQueries({ queryKey: keys.orders.all });
    },
  });
}

export function useAssignTechnician() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, technician }: { id: number; technician: number }) => {
      const { data } = await apiClient.post<RepairOrder>(`/orders/${id}/assign-technician/`, {
        technician,
      });
      return data;
    },
    onSuccess: async (_data, variables) => {
      await invalidateOrder(queryClient, variables.id);
    },
  });
}

export function useAddOrderWork(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderWorkWrite) => {
      const { data } = await apiClient.post<OrderWork>(`/orders/${orderId}/works/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateOrder(queryClient, orderId);
    },
  });
}

export function useRemoveOrderWork(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (workId: number) => {
      await apiClient.delete(`/orders/${orderId}/works/${workId}/`);
    },
    onSuccess: async () => {
      await invalidateOrder(queryClient, orderId);
    },
  });
}

export function useAddOrderPart(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderPartWrite) => {
      const { data } = await apiClient.post<OrderPart | OrderPart[]>(
        `/orders/${orderId}/parts/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrder(queryClient, orderId);
    },
  });
}

export function useRemoveOrderPart(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (partId: number) => {
      await apiClient.delete(`/orders/${orderId}/parts/${partId}/`);
    },
    onSuccess: async () => {
      await invalidateOrder(queryClient, orderId);
    },
  });
}
