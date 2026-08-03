import axios from "axios";

/**
 * Shared axios client (docs/06-frontend-conventions.md).
 * TODO(слой 02): interceptor 401 → refresh cookie → retry; redirect to login on failure.
 * Access token must not be stored in localStorage.
 */
export const apiClient = axios.create({
  baseURL: "/api/v1",
  withCredentials: true,
  headers: {
    Accept: "application/json",
  },
});
