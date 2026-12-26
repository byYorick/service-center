import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

const DEFAULT_PAGE_SIZE = 25;

export type DataTableParams = {
  page: number;
  pageSize: number;
  ordering?: string;
  search: string;
  filters: Record<string, string>;
};

export type DataTableParamsApi = {
  page: number;
  page_size: number;
  ordering?: string;
  search?: string;
} & Record<string, string | number | undefined>;

type Options = {
  defaultPageSize?: number;
  /** Имена query-параметров фильтров (кроме page/page_size/ordering/search). */
  filterKeys?: string[];
  /**
   * Префикс ключей в URL, чтобы несколько таблиц на странице не пересекались
   * (например `wh` → `wh_page`, `wh_search`).
   */
  prefix?: string;
};

function parsePositiveInt(raw: string | null, fallback: number): number {
  if (!raw) {
    return fallback;
  }
  const n = Number.parseInt(raw, 10);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function keyed(prefix: string | undefined, name: string): string {
  return prefix ? `${prefix}_${name}` : name;
}

/**
 * Состояние списка в query-string: page, page_size, ordering, search и фильтры.
 * Возврат назад по истории восстанавливает таблицу.
 */
export function useDataTableParams(options: Options = {}) {
  const { defaultPageSize = DEFAULT_PAGE_SIZE, filterKeys = [], prefix } = options;
  const [searchParams, setSearchParams] = useSearchParams();

  const pageKey = keyed(prefix, "page");
  const pageSizeKey = keyed(prefix, "page_size");
  const orderingKey = keyed(prefix, "ordering");
  const searchKey = keyed(prefix, "search");

  const params = useMemo<DataTableParams>(() => {
    const filters: Record<string, string> = {};
    for (const key of filterKeys) {
      const value = searchParams.get(keyed(prefix, key));
      if (value) {
        filters[key] = value;
      }
    }
    return {
      page: parsePositiveInt(searchParams.get(pageKey), 1),
      pageSize: parsePositiveInt(searchParams.get(pageSizeKey), defaultPageSize),
      ordering: searchParams.get(orderingKey) ?? undefined,
      search: searchParams.get(searchKey) ?? "",
      filters,
    };
  }, [
    searchParams,
    defaultPageSize,
    filterKeys,
    prefix,
    pageKey,
    pageSizeKey,
    orderingKey,
    searchKey,
  ]);

  const apiParams = useMemo<DataTableParamsApi>(() => {
    const next: DataTableParamsApi = {
      page: params.page,
      page_size: params.pageSize,
      ordering: params.ordering,
      search: params.search || undefined,
      ...params.filters,
    };
    return next;
  }, [params]);

  const patchParams = useCallback(
    (patch: {
      page?: number;
      pageSize?: number;
      ordering?: string | null;
      search?: string | null;
      filters?: Record<string, string | null | undefined>;
    }) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);

          const page = patch.page ?? parsePositiveInt(prev.get(pageKey), 1);
          const pageSize =
            patch.pageSize ?? parsePositiveInt(prev.get(pageSizeKey), defaultPageSize);

          if (page <= 1) {
            next.delete(pageKey);
          } else {
            next.set(pageKey, String(page));
          }

          if (pageSize === defaultPageSize) {
            next.delete(pageSizeKey);
          } else {
            next.set(pageSizeKey, String(pageSize));
          }

          if (patch.ordering !== undefined) {
            if (!patch.ordering) {
              next.delete(orderingKey);
            } else {
              next.set(orderingKey, patch.ordering);
            }
          }

          if (patch.search !== undefined) {
            if (!patch.search) {
              next.delete(searchKey);
            } else {
              next.set(searchKey, patch.search);
            }
          }

          if (patch.filters) {
            for (const [key, value] of Object.entries(patch.filters)) {
              const urlKey = keyed(prefix, key);
              if (value === null || value === undefined || value === "") {
                next.delete(urlKey);
              } else {
                next.set(urlKey, value);
              }
            }
          }

          return next;
        },
        { replace: true },
      );
    },
    [defaultPageSize, setSearchParams, pageKey, pageSizeKey, orderingKey, searchKey, prefix],
  );

  const setPage = useCallback(
    (page: number, pageSize?: number) => {
      patchParams({
        page,
        pageSize,
      });
    },
    [patchParams],
  );

  const setOrdering = useCallback(
    (ordering?: string) => {
      patchParams({ ordering: ordering ?? null, page: 1 });
    },
    [patchParams],
  );

  const setSearch = useCallback(
    (search: string) => {
      patchParams({ search: search || null, page: 1 });
    },
    [patchParams],
  );

  const setFilter = useCallback(
    (key: string, value: string | null | undefined) => {
      patchParams({ filters: { [key]: value }, page: 1 });
    },
    [patchParams],
  );

  return {
    params,
    apiParams,
    setPage,
    setOrdering,
    setSearch,
    setFilter,
    patchParams,
    resetFilters: () =>
      patchParams({
        page: 1,
        search: null,
        filters: Object.fromEntries(filterKeys.map((key) => [key, null])),
      }),
  };
}
