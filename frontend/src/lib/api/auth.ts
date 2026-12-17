import { apiFetch } from "./client";
import { clearTokens, getRefreshToken, setTokens } from "./tokens";
import type { AuthTokenResponse, LoginRequest, RegisterRequest, UserMe } from "./types";

export async function login(payload: LoginRequest): Promise<AuthTokenResponse> {
  const res = await apiFetch<AuthTokenResponse>("/api/v1/auth/login", {
    method: "POST",
    body: payload,
    auth: false,
  });
  setTokens(res.access_token, res.refresh_token);
  return res;
}

export async function register(payload: RegisterRequest): Promise<AuthTokenResponse> {
  const res = await apiFetch<AuthTokenResponse>("/api/v1/auth/register", {
    method: "POST",
    body: payload,
    auth: false,
  });
  setTokens(res.access_token, res.refresh_token);
  return res;
}

export async function getMe(): Promise<UserMe> {
  return apiFetch<UserMe>("/api/v1/users/me", { method: "GET", auth: true });
}

export async function logout(): Promise<void> {
  const refreshToken = getRefreshToken();
  try {
    if (refreshToken) {
      await apiFetch<void>("/api/v1/auth/logout", {
        method: "POST",
        body: { refresh_token: refreshToken },
        auth: true,
        retryOnUnauthorized: false,
      });
    }
  } finally {
    clearTokens();
  }
}
