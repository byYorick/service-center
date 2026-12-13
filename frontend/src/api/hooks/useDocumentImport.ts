import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { downloadCatalogFile } from "./useComponents";

export type DocumentImportConfig = components["schemas"]["OperationsImportConfig"];
export type DocumentImportKind = DocumentImportConfig["kind"];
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
          client.invalidateQueries({ queryKey: keys.procurement.all }),
          client.invalidateQueries({ queryKey: keys.parts.all }),
          client.invalidateQueries({ queryKey: keys.repairCatalog.all }),
        ]);
      }
    },
  });
}
