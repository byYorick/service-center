import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { CreatedPart, PaginatedPartList, Part, PartUpdate, PartWrite } from "../types";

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

export function useCreatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PartWrite) => {
      const { data } = await apiClient.post<CreatedPart>("/parts/", payload);
      return data;
    },
    onSuccess: async (created) => {
      await Promise.all(
        [
          ...(created.cell_codes?.length ? [keys.storageLocations.all] : []),
          keys.parts.all,
          keys.partOptions,
          keys.componentRegistry.list("manufacturers"),
        ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
      );
    },
  });
}

export function useUpdatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: PartUpdate & { id: number }) => {
      const { data } = await apiClient.patch<CreatedPart>(`/parts/${id}/`, payload);
      return data;
    },
    onSuccess: async (_, variables) => {
      await Promise.all(
        [
          ...(variables.card?.cell_by_resistance ? [keys.storageLocations.all] : []),
          keys.parts.all,
          keys.partOptions,
          keys.componentRegistry.list("manufacturers"),
        ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
      );
    },
  });
}

export function useDeactivatePart() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.patch(`/parts/${id}/`, { is_active: false });
    },
    onSuccess: async () => {
      await Promise.all(
        [keys.parts.all, keys.partOptions, keys.componentRegistry.list("manufacturers")].map(
          (queryKey) => queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

export function usePart(id: number) {
  return useQuery({
    queryKey: keys.parts.detail(id),
    enabled: Boolean(id),
    queryFn: async () => (await apiClient.get<Part>("/parts/" + id + "/")).data,
  });
}
