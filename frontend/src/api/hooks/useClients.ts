import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { Client, ClientUpdate, ClientWrite, PaginatedClientList } from "../types";

export function useClients(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.clients.list(params),
    enabled,
    queryFn: async (): Promise<PaginatedClientList> => {
      const { data } = await apiClient.get<PaginatedClientList>("/clients/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useClient(id: number | undefined) {
  return useQuery({
    queryKey: keys.clients.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<Client> => {
      const { data } = await apiClient.get<Client>(`/clients/${id}/`);
      return data;
    },
  });
}

export function useCreateClient() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ClientWrite) => {
      const { data } = await post<Client>("/clients/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
    },
  });
}

export function useUpdateClient() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: ClientUpdate & { id: number }) => {
      const { data } = await apiClient.patch<Client>(`/clients/${id}/`, payload);
      return data;
    },
    onSuccess: async (_data, variables) => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.clients.detail(variables.id) });
    },
  });
}

export function useDeactivateClient() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/clients/${id}/`);
    },
    onSuccess: async (_data, id) => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.clients.detail(id) });
    },
  });
}
