import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import type {
  Client,
  PaginatedClientList,
  PaginatedRepairOrderList,
  PaginatedPartList,
  PaginatedSupplierList,
  PaginatedWarehouseList,
  Part,
  OrderListItem,
  Supplier,
  Warehouse,
} from "../types";

export type EntitySearchKind = "client" | "part" | "warehouse" | "supplier" | "order";

export type EntityOption = {
  value: number;
  label: string;
};

function labelFor(
  kind: EntitySearchKind,
  item: Client | Part | Warehouse | Supplier | OrderListItem,
): string {
  if (kind === "client") {
    const client = item as Client;
    return client.phone ? `${client.name} (${client.phone})` : client.name;
  }
  if (kind === "part") {
    const part = item as Part;
    return `${part.article} — ${part.name}`;
  }
  if (kind === "supplier") {
    const supplier = item as Supplier;
    return supplier.phone ? `${supplier.name} (${supplier.phone})` : supplier.name;
  }
  if (kind === "order") {
    const order = item as OrderListItem;
    return `${order.number} — ${order.client_name}`;
  }
  const warehouse = item as Warehouse;
  return warehouse.code ? `${warehouse.name} (${warehouse.code})` : warehouse.name;
}

function endpoint(kind: EntitySearchKind): string {
  if (kind === "client") {
    return "/clients/";
  }
  if (kind === "part") {
    return "/parts/";
  }
  if (kind === "supplier") {
    return "/suppliers/";
  }
  if (kind === "order") {
    return "/orders/";
  }
  return "/warehouses/";
}

type EntityPage =
  | PaginatedClientList
  | PaginatedPartList
  | PaginatedWarehouseList
  | PaginatedSupplierList
  | PaginatedRepairOrderList;

export function useEntitySearch(
  kind: EntitySearchKind,
  search: string,
  params?: Record<string, string | number | boolean | undefined>,
) {
  return useQuery({
    queryKey: keys.entitySelect(kind, search, params),
    queryFn: async ({ signal }): Promise<EntityOption[]> => {
      const { data } = await apiClient.get<EntityPage>(endpoint(kind), {
        signal,
        params: {
          page: 1,
          page_size: 25,
          search: search || undefined,
          ...params,
        },
      });
      return data.results.map((item) => ({
        value: item.id,
        label: labelFor(kind, item),
      }));
    },
  });
}
