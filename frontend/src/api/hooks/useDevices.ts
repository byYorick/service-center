import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { Device, DeviceUpdate, DeviceWrite, PaginatedDeviceList } from "../types";

export async function fetchClientDevices(
  clientId: number,
  params?: ListQueryParams,
  allPages = false,
  signal?: AbortSignal,
): Promise<PaginatedDeviceList> {
  const readPage = async (page: number) =>
    (
      await apiClient.get<PaginatedDeviceList>(`/clients/${clientId}/devices/`, {
        params: toSearchParams({ ...params, page }),
        signal,
      })
    ).data;
  let page = params?.page ?? 1;
  const data = await readPage(page);
  while (allPages && data.next) {
    const more = await readPage(++page);
    data.results.push(...more.results);
    data.next = more.next;
  }
  return data;
}

export function useClientDevices(
  clientId: number | undefined,
  params?: ListQueryParams,
  allPages = false,
) {
  return useQuery({
    queryKey: keys.clients.devices(clientId ?? 0, allPages ? { ...params, allPages } : params),
    enabled: Boolean(clientId),
    queryFn: async ({ signal }): Promise<PaginatedDeviceList> => {
      return fetchClientDevices(clientId!, params, allPages, signal);
    },
  });
}

export function useDevices(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.devices.list(params),
    queryFn: async (): Promise<PaginatedDeviceList> => {
      const { data } = await apiClient.get<PaginatedDeviceList>("/devices/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useCreateClientDevice(clientId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: DeviceWrite) => {
      const { data } = await post<Device>(`/clients/${clientId}/devices/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.devices.all });
    },
  });
}

export function useUpdateClientDevice(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ deviceId, ...payload }: DeviceUpdate & { deviceId: number }) => {
      const { data } = await apiClient.patch<Device>(
        `/clients/${clientId}/devices/${deviceId}/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.devices.all });
    },
  });
}

export function useDeactivateClientDevice(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (deviceId: number) => {
      await apiClient.delete(`/clients/${clientId}/devices/${deviceId}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.devices.all });
    },
  });
}
