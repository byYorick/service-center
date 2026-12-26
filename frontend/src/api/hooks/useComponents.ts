import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type ComponentUpdate = Schemas["PatchedComponentUpdate"];
export type ParameterDefinition = Schemas["ParameterDefinition"];
export type ParameterDefinitionWrite = Schemas["ParameterDefinitionWrite"];
export type ParameterValue = Schemas["ParameterValue"];
export type ParameterValueWrite = Schemas["ParameterValueWrite"];
export type ImportReport = Schemas["ImportReport"];
type CatalogRegistry = {
  manufacturers: Schemas["Manufacturer"];
  "part-parameter-definitions": ParameterDefinition;
};

type ImportConfig = {
  mode: "inspect" | "preview" | "apply";
  mapping?: Record<string, string>;
  update_fields?: string[];
  token?: string;
};

export function useCatalogRegistry<T extends keyof CatalogRegistry>(registry: T) {
  return useQuery({
    queryKey: keys.componentRegistry.list(registry),
    queryFn: async ({ signal }) => {
      const items: CatalogRegistry[T][] = [];
      for (let page = 1; ; page += 1) {
        const { data } = await apiClient.get<{
          results: CatalogRegistry[T][];
          next?: string | null;
        }>(`/${registry}/`, { params: { page, page_size: 200 }, signal });
        items.push(...data.results);
        if (!data.next) return items;
      }
    },
  });
}

export function useRegisterCatalogItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (
      entry:
        | { registry: "manufacturers"; payload: Schemas["ManufacturerWrite"] }
        | { registry: "part-parameter-definitions"; payload: ParameterDefinitionWrite },
    ) => {
      await apiClient.post(`/${entry.registry}/`, entry.payload);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.componentRegistry.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}

export function useCatalogUnits(enabled: boolean) {
  return useQuery({
    queryKey: keys.componentRegistry.units,
    queryFn: async () =>
      (await apiClient.get<Schemas["CatalogUnits"]>("/part-parameter-units/")).data,
    enabled,
  });
}

export function useComponent(id: number, includeInactive: boolean) {
  return useQuery({
    queryKey: keys.parts.component(id, includeInactive),
    queryFn: async () =>
      (
        await apiClient.get<Schemas["ComponentDetail"]>(`/parts/${id}/component/`, {
          params: { include_inactive: includeInactive || undefined },
        })
      ).data,
  });
}

export function useUpdateComponent(id: number, includeInactive: boolean) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ComponentUpdate) => {
      await apiClient.patch(`/parts/${id}/component/`, payload, {
        params: { include_inactive: includeInactive || undefined },
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}

export function useUploadComponentFile(id: number, includeInactive: boolean) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      await apiClient.post(`/parts/${id}/attachments/`, form, {
        params: { include_inactive: includeInactive || undefined },
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.parts.detail(id) });
    },
  });
}

export function useImportComponents() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, config }: { file: File; config: ImportConfig }) => {
      const form = new FormData();
      form.append("file", file);
      form.append("config", JSON.stringify(config));
      try {
        const { data } = await apiClient.post<ImportReport>("/part-imports/", form);
        return data;
      } catch (error) {
        if (
          axios.isAxiosError<ImportReport>(error) &&
          Array.isArray(error.response?.data?.errors)
        ) {
          return error.response.data;
        }
        throw error;
      }
    },
    onSuccess: async (report, { config }) => {
      if (config.mode === "apply" && report.errors.length === 0) {
        await queryClient.invalidateQueries({ queryKey: keys.parts.all });
        await queryClient.invalidateQueries({
          queryKey: keys.componentRegistry.list("manufacturers"),
        });
      }
    },
  });
}

export async function readCatalogFile(path: string, includeInactive = false) {
  const { data } = await apiClient.get<Blob>(path, {
    responseType: "blob",
    params: { include_inactive: includeInactive || undefined },
  });
  return data;
}
export async function downloadCatalogFile(
  path: string,
  filename: string,
  includeInactive = false,
): Promise<void> {
  const data = await readCatalogFile(path, includeInactive);
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
