import assert from "node:assert/strict";
import test from "node:test";
import { ApiRequestError } from "../client";
import {
  completeSongUpload,
  initSongUpload,
  listMySongs,
  retryFailedSongUpload,
} from "../uploads";

test("artist upload helpers send init, complete, retry, and list requests", async () => {
  const requests: Array<{ path: string; method: string; body?: string }> = [];
  const mockFetch: typeof fetch = async (input, init) => {
    const url = new URL(typeof input === "string" ? input : input.toString());
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    requests.push({ path: `${url.pathname}${url.search}`, method, body });

    if (url.pathname === "/api/v1/songs/upload-init" && method === "POST") {
      return new Response(
        JSON.stringify({
          song_id: "song-1",
          version: 1,
          asset_id: "asset-1",
          upload: {
            method: "PUT",
            url: "http://localhost:9000/sonara-originals/originals/song-1/v1/source.mp3",
            headers: { "Content-Type": "audio/mpeg" },
            expires_at: "2026-12-17T22:00:00Z",
          },
          status: "UPLOADING",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.pathname === "/api/v1/songs/song-1/upload-complete" && method === "POST") {
      return new Response(JSON.stringify({ song_id: "song-1", status: "PROCESSING" }), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.pathname === "/api/v1/songs/song-1/retry" && method === "POST") {
      return new Response(
        JSON.stringify({ song_id: "song-1", asset_id: "asset-1", status: "PROCESSING" }),
        { status: 202, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.pathname === "/api/v1/artists/me/songs" && method === "GET") {
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(null, { status: 204 });
  };

  const init = await initSongUpload(
    {
      title: "Aurora",
      album_id: null,
      explicit: false,
      file_name: "aurora.mp3",
      content_type: "audio/mpeg",
      size_bytes: 1234,
    },
    { fetchImpl: mockFetch },
  );
  const complete = await completeSongUpload(
    "song-1",
    { asset_id: "asset-1", sha256: "a".repeat(64) },
    { fetchImpl: mockFetch },
  );
  const retried = await retryFailedSongUpload("song-1", { fetchImpl: mockFetch });
  const page = await listMySongs({ limit: 20, status: "FAILED", fetchImpl: mockFetch });

  assert.equal(init.asset_id, "asset-1");
  assert.equal(complete.status, "PROCESSING");
  assert.equal(retried.status, "PROCESSING");
  assert.deepEqual(page.items, []);
  assert.deepEqual(
    requests.map((request) => `${request.method} ${request.path}`),
    [
      "POST /api/v1/songs/upload-init",
      "POST /api/v1/songs/song-1/upload-complete",
      "POST /api/v1/songs/song-1/retry",
      "GET /api/v1/artists/me/songs?limit=20&status=FAILED",
    ],
  );
});

test("artist upload init maps API validation failures", async () => {
  const mockFetch: typeof fetch = async () =>
    new Response(
      JSON.stringify({
        error: { code: "unsupported_type", message: "Unsupported audio content type." },
      }),
      { status: 400, headers: { "Content-Type": "application/json" } },
    );

  await assert.rejects(
    () =>
      initSongUpload(
        {
          title: "Aurora",
          file_name: "aurora.txt",
          content_type: "text/plain",
          size_bytes: 1234,
        },
        { fetchImpl: mockFetch },
      ),
    (error: unknown) =>
      error instanceof ApiRequestError &&
      error.status === 400 &&
      error.code === "unsupported_type",
  );
});
