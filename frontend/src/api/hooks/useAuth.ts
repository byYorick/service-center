import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient, bootstrapSession } from "../client";
import { keys } from "../keys";
import { setAccessToken } from "../token";
import type { AccessToken, LoginPayload, Me } from "../types";

export async function fetchMe(): Promise<Me> {
  const { data } = await apiClient.get<Me>("/auth/me/");
  return data;
}

export function useBootstrapAuth() {
  return useQuery({
    queryKey: keys.auth.bootstrap,
    queryFn: bootstrapSession,
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

export function useMe(enabled: boolean) {
  return useQuery({
    queryKey: keys.auth.me,
    queryFn: fetchMe,
    enabled,
    retry: false,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoginPayload) => {
      const { data } = await apiClient.post<AccessToken>("/auth/login/", payload);
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "auth" });
      setAccessToken(data.access);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.auth.me });
    },
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await apiClient.post("/auth/logout/");
      } finally {
        setAccessToken(null);
      }
    },
    onSettled: () => {
      queryClient.setQueryData(keys.auth.me, null);
      queryClient.clear();
    },
  });
}
