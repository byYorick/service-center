/** Query-параметры списков по docs/05 и контракту слоя 03. */

export type ListQueryParams = {
  page?: number;
  page_size?: number;
  ordering?: string;
  search?: string;
  [key: string]: string | number | boolean | null | undefined;
};

export function toSearchParams(params: ListQueryParams | undefined): Record<string, string> {
  if (!params) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    out[key] = String(value);
  }
  return out;
}
