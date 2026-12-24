import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import type { PaginatedUserList, User, UserCreate, UserUpdate } from "../types";

export function useUsers(options?: { enabled?: boolean; page?: number; search?: string }) {
  const params = {
    page: options?.page,
    search: options?.search || undefined,
    page_size: options?.page ? 20 : 100,
  };
  return useQuery({
    queryKey: keys.users.list(params),
    enabled: options?.enabled ?? true,
    queryFn: async (): Promise<PaginatedUserList> => {
      const { data } = await apiClient.get<PaginatedUserList>("/users/", { params });
      return data;
    },
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: UserCreate) => {
      const { data } = await apiClient.post<User>("/users/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.users.all });
    },
  });
}

export function useUpdateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: UserUpdate & { id: number }) => {
      const { data } = await apiClient.patch<User>(`/users/${id}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.users.all });
    },
  });
}
