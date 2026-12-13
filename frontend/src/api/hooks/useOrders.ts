import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  BoardResponse,
  BulkTransitionResult,
  BulkTransitionWrite,
  OrderBulkCreateResult,
  OrderBulkCreateWrite,
  OrderCreateWrite,
  OrderPart,
  OrderPartWrite,
  OrderPartsBulkResult,
  OrderStatusChange,
  OrderTransitionResult,
  OrderTransitionWrite,
  OrderUpdateWrite,
  OrderWork,
  OrderWorkWrite,
  OrderWorksBulkResult,
  OpenWarrantyReturnWrite,
  PaginatedRepairOrderList,
  PaginatedStatusChangeList,
  RepairOrder,
  TechnicianOption,
} from "../types";

async function invalidateOrder(
  queryClient: ReturnType<typeof useQueryClient>,
  id: number,
  stock = false,
) {
  const affected = [
    keys.orders.detail(id),
    keys.orders.lists,
    keys.orders.boards,
    keys.orders.history(id),
    keys.reports.all,
    ...(stock ? [keys.orders.requirements(id), keys.stock.all, keys.lots.all] : []),
  ];
  await Promise.all(affected.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
}

export function useOrders(params?: ListQueryParams, options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: keys.orders.list(params),
    enabled: options?.enabled ?? true,
    queryFn: async (): Promise<PaginatedRepairOrderList> => {
      const { data } = await apiClient.get<PaginatedRepairOrderList>("/orders/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useOrderBoard(params?: ListQueryParams, options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: keys.orders.board(params),
    enabled: options?.enabled ?? true,
    queryFn: async (): Promise<BoardResponse> => {
      const { data } = await apiClient.get<BoardResponse>("/orders/board/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

/** Активные мастера для назначения и фильтра (доступно приёмщику, не только admin). */
export function useTechnicians(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: keys.technicians.list,
    enabled: options?.enabled ?? true,
    queryFn: async (): Promise<TechnicianOption[]> => {
      const { data } = await apiClient.get<TechnicianOption[]>("/orders/technicians/");
      return data;
    },
  });
}

export async function fetchOrder(id: number): Promise<RepairOrder> {
  const { data } = await apiClient.get<RepairOrder>(`/orders/${id}/`);
  return data;
}

export function useOrder(id: number | undefined) {
  return useQuery({
    queryKey: keys.orders.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: () => fetchOrder(id!),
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
      await Promise.all(
        [keys.orders.all, keys.reports.all].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

export function useCreateOrdersBulk() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderBulkCreateWrite) => {
      const { data } = await apiClient.post<OrderBulkCreateResult>("/orders/", payload);
      return data;
    },
    onSuccess: async () => {
      await Promise.all(
        [keys.orders.all, keys.reports.all].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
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
      await invalidateOrder(queryClient, variables.id, true);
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

export function useAddOrderWorks(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (items: OrderWorkWrite[]) => {
      const { data } = await apiClient.post<OrderWorksBulkResult>(`/orders/${orderId}/works/`, {
        items,
      });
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
      await invalidateOrder(queryClient, orderId, true);
    },
  });
}

export function useAddOrderParts(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (items: OrderPartWrite[]) => {
      const { data } = await apiClient.post<OrderPartsBulkResult>(`/orders/${orderId}/parts/`, {
        items,
      });
      return data;
    },
    onSuccess: async () => {
      await invalidateOrder(queryClient, orderId, true);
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
      await invalidateOrder(queryClient, orderId, true);
    },
  });
}

export function useSetOrderPartAlternative(orderId: number, lineId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (alternative: number | null) =>
      apiClient.patch<OrderPart>(`/orders/${orderId}/parts/${lineId}/alternative/`, {
        alternative,
      }),
    onSuccess: () => invalidateOrder(queryClient, orderId, true),
  });
}

export function useBulkTransitionOrders() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: BulkTransitionWrite) => {
      const { data } = await apiClient.post<BulkTransitionResult>(
        "/orders/bulk-transition/",
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await Promise.all(
        [keys.orders.all, keys.reports.all].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}
