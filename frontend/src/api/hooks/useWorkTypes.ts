import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { PaginatedWorkTypeList, WorkType, WorkTypeUpdate, WorkTypeWrite } from "../types";

export function useWorkTypes(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.workTypes.list(params),
    enabled,
    queryFn: async (): Promise<PaginatedWorkTypeList> => {
      const { data } = await apiClient.get<PaginatedWorkTypeList>("/work-types/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useCreateWorkType() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: WorkTypeWrite) => {
      const { data } = await post<WorkType>("/work-types/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.workTypes.all });
    },
  });
}

export function useUpdateWorkType() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: WorkTypeUpdate & { id: number }) => {
      const { data } = await apiClient.patch<WorkType>(`/work-types/${id}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.workTypes.all });
    },
  });
}

export function useDeactivateWorkType() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/work-types/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.workTypes.all });
    },
  });
}
