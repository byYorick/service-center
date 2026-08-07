import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { Device, DeviceUpdate, DeviceWrite, PaginatedDeviceList } from "../types";

export function useClientDevices(clientId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.clients.devices(clientId ?? 0, params),
    enabled: Boolean(clientId),
    queryFn: async (): Promise<PaginatedDeviceList> => {
      const { data } = await apiClient.get<PaginatedDeviceList>(`/clients/${clientId}/devices/`, {
        params: toSearchParams(params),
      });
      return data;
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
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: DeviceWrite) => {
      const { data } = await apiClient.post<Device>(`/clients/${clientId}/devices/`, payload);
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
