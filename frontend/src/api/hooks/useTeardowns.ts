import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  PaginatedTeardownList,
  Teardown,
  TeardownAllocationPreview,
  TeardownAllocationPreviewLine,
  TeardownItem,
  TeardownItemUpdate,
  TeardownItemWrite,
  TeardownListItem,
  TeardownStatus,
  TeardownUpdate,
  TeardownVoidWrite,
  TeardownWrite,
} from "../types";

export type {
  Teardown,
  TeardownAllocationPreview,
  TeardownAllocationPreviewLine,
  TeardownItem,
  TeardownItemUpdate,
  TeardownItemWrite,
  TeardownListItem,
  TeardownStatus,
  TeardownUpdate,
  TeardownVoidWrite,
  TeardownWrite,
};

async function invalidateTeardown(queryClient: ReturnType<typeof useQueryClient>, id?: number) {
  await queryClient.invalidateQueries({ queryKey: keys.teardowns.all });
  if (id != null) {
    await queryClient.invalidateQueries({ queryKey: keys.teardowns.detail(id) });
    await queryClient.invalidateQueries({
      queryKey: keys.teardowns.allocationPreview(id),
    });
  }
}

export function useTeardowns(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.teardowns.list(params),
    queryFn: async (): Promise<PaginatedTeardownList> => {
      const { data } = await apiClient.get<PaginatedTeardownList>("/teardowns/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useTeardown(id: number | undefined) {
  return useQuery({
    queryKey: keys.teardowns.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<Teardown> => {
      const { data } = await apiClient.get<Teardown>(`/teardowns/${id}/`);
      return data;
    },
  });
}

/** Живой пересчёт распределения себестоимости (BR-37); итоги только с сервера (AR-24). */
export function useTeardownAllocationPreview(id: number | undefined, enabled = true) {
  return useQuery({
    queryKey: keys.teardowns.allocationPreview(id ?? 0),
    enabled: Boolean(id) && enabled,
    queryFn: async (): Promise<TeardownAllocationPreview> => {
      const { data } = await apiClient.get<TeardownAllocationPreview>(
        `/teardowns/${id}/allocation-preview/`,
      );
      return data;
    },
  });
}

export function useCreateTeardown() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: TeardownWrite) => {
      const { data } = await post<Teardown>("/teardowns/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.teardowns.all });
    },
  });
}

export function useUpdateTeardown(teardownId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: TeardownUpdate) => {
      const { data } = await apiClient.patch<Teardown>(`/teardowns/${teardownId}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateTeardown(queryClient, teardownId);
    },
  });
}

export function useDeleteTeardown() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/teardowns/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.teardowns.all });
    },
  });
}

export function useAddTeardownItem(teardownId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: TeardownItemWrite) => {
      const { data } = await post<TeardownItem>(`/teardowns/${teardownId}/items/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateTeardown(queryClient, teardownId);
    },
  });
}

export function useUpdateTeardownItem(teardownId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    scope: { id: `teardown-items-${teardownId}` },
    mutationFn: async ({ itemId, ...payload }: TeardownItemUpdate & { itemId: number }) => {
      const { data } = await apiClient.patch<TeardownItem>(
        `/teardowns/${teardownId}/items/${itemId}/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateTeardown(queryClient, teardownId);
    },
  });
}

export function useDeleteTeardownItem(teardownId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (itemId: number) => {
      await apiClient.delete(`/teardowns/${teardownId}/items/${itemId}/`);
    },
    onSuccess: async () => {
      await invalidateTeardown(queryClient, teardownId);
    },
  });
}

export function usePostTeardown() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await post<Teardown>(`/teardowns/${id}/post/`, {});
      return data;
    },
    onSuccess: async (_data, id) => {
      await invalidateTeardown(queryClient, id);
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.all });
    },
  });
}

export function useVoidTeardown() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: number; reason: string }) => {
      const body: TeardownVoidWrite = { reason };
      const { data } = await post<Teardown>(`/teardowns/${id}/void/`, body);
      return data;
    },
    onSuccess: async (_data, { id }) => {
      await invalidateTeardown(queryClient, id);
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.all });
    },
  });
}
