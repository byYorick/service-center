import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { PaginatedPartList, Part, PartUpdate, PartWrite } from "../types";

export function useParts(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.parts.list(params),
    queryFn: async (): Promise<PaginatedPartList> => {
      const { data } = await apiClient.get<PaginatedPartList>("/parts/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function usePart(id: number | undefined) {
  return useQuery({
    queryKey: keys.parts.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<Part> => {
      const { data } = await apiClient.get<Part>(`/parts/${id}/`);
      return data;
    },
  });
}

export function useCreatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PartWrite) => {
      const { data } = await apiClient.post<Part>("/parts/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}

export function useUpdatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: PartUpdate & { id: number }) => {
      const { data } = await apiClient.patch<Part>(`/parts/${id}/`, payload);
      return data;
    },
    onSuccess: async (_data, variables) => {
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.detail(variables.id) });
    },
  });
}

export function useDeactivatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/parts/${id}/`);
    },
    onSuccess: async (_data, id) => {
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.detail(id) });
    },
  });
}
