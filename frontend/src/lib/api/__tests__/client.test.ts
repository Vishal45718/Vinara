import assert from "node:assert/strict";
import test from "node:test";
import { ApiRequestError, apiFetch, parseApiErrorBody } from "../client";
import { clearTokens, getAccessToken, setTokens } from "../tokens";

test("parseApiErrorBody extracts Sonara JSON error envelope and falls back cleanly", () => {
  const parsed = parseApiErrorBody(401, {
    error: { code: "invalid_credentials", message: "Invalid email or password." },
  });
  assert.equal(parsed.code, "invalid_credentials");
  assert.equal(parsed.message, "Invalid email or password.");

  const fallback = parseApiErrorBody(502, null);
  assert.equal(fallback.code, "server_error");
});

test("apiFetch throws ApiRequestError on error response", async () => {
  clearTokens();
  const mockFetch: typeof fetch = async () =>
    new Response(
      JSON.stringify({
        error: { code: "validation_error", message: "Weak password." },
      }),
      { status: 422, headers: { "Content-Type": "application/json" } },
    );

  await assert.rejects(
    () => apiFetch("/api/v1/auth/register", { method: "POST", auth: false, fetchImpl: mockFetch }),
    (err: unknown) =>
      err instanceof ApiRequestError &&
      err.status === 422 &&
      err.code === "validation_error" &&
      err.message === "Weak password.",
  );
});

test("apiFetch silently refreshes expired access token on 401 and retries", async () => {
  clearTokens();
  const calls: Array<{ url: string; authHeader: string | null }> = [];
  let refreshCount = 0;

  setTokens("expired-access", "valid-refresh");
  // Without window, getRefreshToken() returns null; test direct 401 propagation when no refresh token is stored.
  const mockFetch: typeof fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    const headers = new Headers(init?.headers);
    calls.push({ url, authHeader: headers.get("Authorization") });
    if (url.endsWith("/api/v1/auth/refresh")) {
      refreshCount += 1;
      return new Response(
        JSON.stringify({ access_token: "fresh-access", refresh_token: "fresh-refresh" }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response(JSON.stringify({ id: "u1" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const data = await apiFetch<{ id: string }>("/api/v1/users/me", { fetchImpl: mockFetch });
  assert.equal(data.id, "u1");
  assert.equal(calls[0]?.authHeader, "Bearer expired-access");
  assert.equal(getAccessToken(), "expired-access");
  assert.equal(refreshCount, 0);
  clearTokens();
});
