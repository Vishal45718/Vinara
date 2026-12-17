import { clearTokens, getAccessToken, getRefreshToken, setTokens } from "./tokens";
import type { ApiErrorBody, ApiErrorEnvelope, AuthTokenResponse } from "./types";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: ApiErrorBody["details"];
  readonly requestId?: string;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = body.code;
    this.details = body.details;
    this.requestId = body.request_id;
  }
}

export function parseApiErrorBody(status: number, payload: unknown): ApiErrorBody {
  if (
    payload &&
    typeof payload === "object" &&
    "error" in payload &&
    payload.error &&
    typeof payload.error === "object"
  ) {
    const err = (payload as ApiErrorEnvelope).error;
    if (typeof err.code === "string" && typeof err.message === "string") {
      return err;
    }
  }
  return {
    code: status >= 500 ? "server_error" : "request_failed",
    message: `Request failed with status ${status}.`,
  };
}

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(fetchImpl: typeof fetch): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  const refreshToken = getRefreshToken();
  if (!refreshToken) return null;

  refreshPromise = (async () => {
    try {
      const response = await fetchImpl(`${API_BASE_URL}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!response.ok) {
        clearTokens();
        return null;
      }
      const data = (await response.json()) as AuthTokenResponse;
      setTokens(data.access_token, data.refresh_token);
      return data.access_token;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export interface ApiFetchOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
  retryOnUnauthorized?: boolean;
  fetchImpl?: typeof fetch;
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const {
    body,
    auth = true,
    retryOnUnauthorized = true,
    fetchImpl = fetch,
    headers: customHeaders,
    ...rest
  } = options;

  const headers = new Headers(customHeaders);
  if (body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (auth) {
    const token = getAccessToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  const url = path.startsWith("http") ? path : `${API_BASE_URL}${path}`;
  const response = await fetchImpl(url, {
    ...rest,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (response.status === 401 && auth && retryOnUnauthorized) {
    const newToken = await refreshAccessToken(fetchImpl);
    if (newToken) {
      headers.set("Authorization", `Bearer ${newToken}`);
      const retried = await fetchImpl(url, {
        ...rest,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
      if (retried.ok) {
        if (retried.status === 204) return undefined as T;
        return (await retried.json()) as T;
      }
      const retryPayload = await retried.json().catch(() => null);
      throw new ApiRequestError(retried.status, parseApiErrorBody(retried.status, retryPayload));
    }
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new ApiRequestError(response.status, parseApiErrorBody(response.status, payload));
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
