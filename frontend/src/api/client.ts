import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";
import { getAccessToken, setAccessToken } from "./token";

type RetriableConfig = InternalAxiosRequestConfig & { _retry?: boolean };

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
  const token = getAccessToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = apiClient
      .post<{ access: string }>("/auth/refresh/")
      .then((response) => {
        const access = response.data.access;
        setAccessToken(access);
        return access;
      })
      .catch(() => {
        setAccessToken(null);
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
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as RetriableConfig | undefined;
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
