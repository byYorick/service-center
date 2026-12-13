import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";

type Schemas = components["schemas"];
export type OrderEquipmentWrite = Schemas["PatchedOrderEquipmentWrite"];
export type Catalog = {
  "equipment-models": Schemas["EquipmentModel"];
  "equipment-revisions": Schemas["EquipmentRevision"];
  "board-revisions": Schemas["BoardRevision"];
  "fault-codes": Schemas["FaultCode"];
};
export type CatalogPath = keyof Catalog;
export type EquipmentLists = Catalog & {
  "orders/device-locations": Schemas["DeviceLocationOption"];
};

export function useEquipmentList<Path extends keyof EquipmentLists>(
  path: Path,
  params: ListQueryParams,
  enabled = true,
) {
  return useQuery({
    queryKey: keys.equipment.list(path, params),
    enabled,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<{ results: EquipmentLists[Path][]; count: number }>(`/${path}/`, {
          params: toSearchParams(params),
          signal,
        })
      ).data,
  });
}

export function useEquipmentOption(path: keyof EquipmentLists, id?: number | null) {
  return useQuery({
    queryKey: keys.equipment.detail(path, id),
    enabled: Boolean(id) && path !== "orders/device-locations",
    queryFn: async ({ signal }) =>
      (await apiClient.get<EquipmentLists[keyof EquipmentLists]>(`/${path}/${id}/`, { signal }))
        .data,
  });
}

export function useSaveEquipment() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      path,
      id,
      fields,
    }: {
      path: CatalogPath;
      id?: number;
      fields: Record<string, string | number | null>;
    }) => {
      if (id) return apiClient.patch(`/${path}/${id}/`, fields);
      return apiClient.post(`/${path}/`, fields);
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.equipment.all }),
        client.invalidateQueries({ queryKey: keys.orders.all }),
        client.invalidateQueries({ queryKey: keys.clients.all }),
        client.invalidateQueries({ queryKey: keys.devices.all }),
      ]);
    },
  });
}

export function useUpdateOrderEquipment(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (fields: OrderEquipmentWrite) =>
      apiClient.patch(`/orders/${id}/equipment/`, fields),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.orders.all }),
  });
}
