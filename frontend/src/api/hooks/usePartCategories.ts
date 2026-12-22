import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  PaginatedPartCategoryList,
  PartCategory,
  PartCategoryUpdate,
  PartCategoryWrite,
} from "../types";

export function usePartCategories(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.partCategories.list(params),
    queryFn: async (): Promise<PaginatedPartCategoryList> => {
      const { data } = await apiClient.get<PaginatedPartCategoryList>("/part-categories/", {
        params: toSearchParams(params),
      });
      const results = [...data.results];
      let next = data.next;
      for (let page = 2; next && !params?.page; page++) {
        const response = await apiClient.get<PaginatedPartCategoryList>("/part-categories/", {
          params: toSearchParams({ ...params, page }),
        });
        results.push(...response.data.results);
        next = response.data.next;
      }
      return { ...data, results, next };
    },
  });
}

export function useCreatePartCategory() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PartCategoryWrite) => {
      const { data } = await apiClient.post<PartCategory>("/part-categories/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.partCategories.all });
    },
  });
}

export function useUpdatePartCategory() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: PartCategoryUpdate & { id: number }) => {
      const { data } = await apiClient.patch<PartCategory>(`/part-categories/${id}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.partCategories.all });
    },
  });
}

export function useDeactivatePartCategory() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/part-categories/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.partCategories.all });
    },
  });
}
