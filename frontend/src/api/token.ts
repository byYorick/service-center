/** In-memory access token. Never persist to localStorage/sessionStorage. */

let accessToken: string | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

// Только для защиты от повтора запроса в другом сеансе. Права проверяет API.
export function sessionId(token: string | null): string | null {
  if (!token) return null;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.sid === "string" ? payload.sid : null;
  } catch {
    return null;
  }
}
