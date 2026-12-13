import axios from "axios";

/** Конверт ошибки из docs/05; в OpenAPI пока нет отдельной schema. */
type ApiErrorBody = {
  detail?: string;
  code?: string;
  rule?: string;
  fields?: Record<string, string[]>;
};

export function getApiErrorDetail(error: unknown, fallback = "Произошла ошибка"): string {
  if (axios.isAxiosError(error)) {
    const body = error.response?.data as ApiErrorBody | undefined;
    if (body?.detail) {
      return body.detail;
    }
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function getApiFieldErrors(error: unknown): Record<string, string[]> {
  if (!axios.isAxiosError(error)) {
    return {};
  }
  const body = error.response?.data as ApiErrorBody | undefined;
  return body?.fields ?? {};
}

export function isRequestRejected(error: unknown): boolean {
  const status = axios.isAxiosError(error) ? error.response?.status : undefined;
  return status !== undefined && status >= 400 && status < 500 && status !== 408;
}
