import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components, paths } from "../generated/schema";
import { keys } from "../keys";
import { downloadCatalogFile } from "./useComponents";

export type DocumentImportKind =
  paths["/api/v1/document-imports/template/"]["get"]["parameters"]["query"]["kind"];
export type DocumentImportConfig = {
  kind: DocumentImportKind;
  mode: "inspect" | "preview" | "apply";
  mapping?: Record<string, string>;
  token?: string;
  update_offers?: boolean;
};
type Report = components["schemas"]["OperationsImportReport"];

export function downloadImportTemplate(kind: DocumentImportKind) {
  return downloadCatalogFile(
    `/document-imports/template/?kind=${kind}`,
    `${kind}-template.xlsx`,
    false,
  );
}

export function useDocumentImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, config }: { file: File; config: DocumentImportConfig }) => {
      const data = new FormData();
      data.set("file", file);
      data.set("config", JSON.stringify(config));
      return (await apiClient.post<Report>("/document-imports/", data)).data;
    },
    onSuccess: async (_, { config }) => {
      if (config.mode === "apply") {
        await Promise.all([
          client.invalidateQueries({ queryKey: keys.stock.all }),
          client.invalidateQueries({ queryKey: keys.purchases.all }),
          client.invalidateQueries({ queryKey: keys.procurement.all }),
          client.invalidateQueries({ queryKey: keys.parts.all }),
          client.invalidateQueries({ queryKey: keys.repairCatalog.all }),
        ]);
      }
    },
  });
}
