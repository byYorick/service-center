import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";
import { getAccessToken, sessionId, setAccessToken } from "./token";

type RetriableConfig = InternalAxiosRequestConfig & {
  _session?: string | null;
  _retry?: boolean;
  _retryWrite?: boolean;
};

const replayablePosts = [
  /^\/labels\/print(?:-batch)?\/$/,
  /^\/print-jobs\/\d+\/retry\/$/,
  /^\/orders\/bulk-transition\/$/,
  /^\/loaner-repairs\/(?:\d+\/(?:parts|works)\/)?$/,
  /^\/teardowns\/(?:\d+\/items\/)?$/,
  /^\/clients\/(?:\d+\/(?:devices|warehouses)\/)?$/,
  /^\/(?:inventories|storage-locations|work-types)\/$/,
  /^\/purchases\/$/,
  /^\/orders\/\d+\/repair-kits\/$/,
  /^\/repair-kits\/$/,
  /^\/repair-cases\/\d+\/revisions(?:\/\d+\/state)?\/$/,
  /^\/(?:orders|loaner-items|client-receipts)\/$/,
  /^\/orders\/\d+\/(?:payments|refund|parts|works|loaners|transition|open-warranty-return)\/$/,
  /^\/(?:purchases|sales|teardowns|loaner-repairs)\/\d+\/(?:post|void)\/$/,
  /^\/orders\/\d+\/part-requirements\/(?:\d+\/(?:cancel|reserve|reserve-and-use|reservations\/\d+\/(?:issue|use|release|return|scrap|quarantine))\/)?$/,
  /^\/(?:supplier-offers|purchase-requests)\/$/,
  /^\/purchase-requests\/\d+\/(?:confirm|cancel|receipts)\/$/,
  /^\/orders\/\d+\/(?:approvals|diagnostics(?:\/templates|\/addendum|\/\d+\/versions)?)\/$/,
  /^\/orders\/\d+\/(?:quality|repair-case)\/$/,
  /^\/quality\/templates\/$/,
  /^\/sales\/(?:\d+\/(?:items|returns)\/)?$/,
  /^\/cash\/(?:manual|\d+\/reverse)\/$/,
  /^\/loaner-issues\/\d+\/(?:return|exchange|lost)\/$/,
  /^\/loaner-items\/\d+\/write-off\/$/,
  /^\/stock\/(?:transfers|write-offs(?:\/batch)?|openings|quarantine-releases)\/$/,
  /^\/inventories\/\d+\/apply\/$/,
  /^\/clients\/\d+\/stock\/(?:take-for-repair|return|receive-removed)\/$/,
];

function isReplayableWrite(method: string | undefined, url: string | undefined): boolean {
  const path = url?.split("?", 1)[0] ?? "";
  if (method === "put" && /^\/inventories\/\d+\/lines\/$/.test(path)) return true;
  if (method === "post") {
    return replayablePosts.some((pattern) => pattern.test(path));
  }
  return method === "delete" && /^\/orders\/\d+\/(?:parts|works)\/\d+\/$/.test(path);
}

export function newReplayKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

/**
 * Shared axios client (docs/06-frontend-conventions.md).
 * Access token lives in memory only; refresh — httpOnly cookie.
 */
export const apiClient = axios.create({
  baseURL: "/api/v1",
  withCredentials: true,
  headers: {
    Accept: "application/json",
  },
});

apiClient.interceptors.request.use((config) => {
  if (config.method && ["post", "put", "patch", "delete"].includes(config.method)) {
    config.headers.set("X-Requested-With", "XMLHttpRequest");
  }
  if (isReplayableWrite(config.method, config.url) && !config.headers.has("Idempotency-Key")) {
    config.headers.set("Idempotency-Key", newReplayKey());
  }
  const token = getAccessToken();
  const request = config as RetriableConfig;
  if (request._session !== undefined && request._session !== sessionId(token)) {
    throw new axios.CanceledError("Сеанс сотрудника изменился");
  }
  request._session = sessionId(token);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    const previous = sessionId(getAccessToken());
    refreshPromise = apiClient
      .post<{ access: string }>("/auth/refresh/")
      .then((response) => {
        const access = response.data.access;
        if (previous !== sessionId(getAccessToken()) || previous !== sessionId(access)) {
          return null;
        }
        setAccessToken(access);
        return access;
      })
      .catch(() => {
        if (previous === sessionId(getAccessToken())) setAccessToken(null);
        return null;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

function isAuthPath(url: string | undefined): boolean {
  if (!url) {
    return false;
  }
  return url.includes("/auth/login") || url.includes("/auth/refresh");
}

apiClient.interceptors.response.use(
  (response) => {
    const initial = (response.config as RetriableConfig)._session;
    if (!isAuthPath(response.config.url) && initial !== sessionId(getAccessToken())) {
      throw new axios.CanceledError("Сеанс сотрудника изменился");
    }
    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as RetriableConfig | undefined;
    if (original && original._session !== sessionId(getAccessToken())) {
      return Promise.reject(error);
    }
    const transient = error.response
      ? [502, 503, 504].includes(error.response.status)
      : ["ERR_NETWORK", "ECONNABORTED", "ETIMEDOUT"].includes(error.code ?? "");
    if (
      original &&
      isReplayableWrite(original.method, original.url) &&
      original.headers.has("Idempotency-Key") &&
      !original._retryWrite &&
      transient
    ) {
      original._retryWrite = true;
      return apiClient(original);
    }

    if (
      !original ||
      error.response?.status !== 401 ||
      original._retry ||
      isAuthPath(original.url)
    ) {
      return Promise.reject(error);
    }

    original._retry = true;
    const access = await refreshAccessToken();
    if (!access) {
      const next = `${window.location.pathname}${window.location.search}`;
      if (!window.location.pathname.startsWith("/login")) {
        window.location.assign(`/login?next=${encodeURIComponent(next)}`);
      }
      return Promise.reject(error);
    }

    original.headers.Authorization = `Bearer ${access}`;
    return apiClient(original);
  },
);

export async function bootstrapSession(): Promise<boolean> {
  try {
    const { data } = await apiClient.post<{ access: string }>("/auth/refresh/");
    setAccessToken(data.access);
    return true;
  } catch {
    setAccessToken(null);
    return false;
  }
}
