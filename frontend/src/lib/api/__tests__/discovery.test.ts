import assert from "node:assert/strict";
import test from "node:test";
import { apiFetch } from "../client";
import type { CursorPage, NewReleaseAlbum, TrendingResponse } from "../types";

test("discovery endpoints parse trending and new releases payloads", async () => {
  const urls: string[] = [];
  const mockFetch: typeof fetch = async (input) => {
    const url = typeof input === "string" ? input : input.toString();
    urls.push(url);
    if (url.includes("/api/v1/trending")) {
      return new Response(
        JSON.stringify({
          window: "1d",
          songs: [
            {
              song_id: "s1",
              title: "Midnight Echo",
              duration_ms: 195_000,
              valid_plays: 42,
              artist_names: ["Luna"],
            },
          ],
        } satisfies TrendingResponse),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response(
      JSON.stringify({
        items: [
          {
            id: "alb-1",
            title: "First Light",
            album_type: "album",
            release_date: "2026-12-01",
            cover_url: null,
            artist: { id: "art-1", name: "Luna" },
          },
        ],
        next_cursor: null,
      } satisfies CursorPage<NewReleaseAlbum>),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };

  const trending = await apiFetch<TrendingResponse>("/api/v1/trending?window=1d", {
    auth: false,
    fetchImpl: mockFetch,
  });
  const releases = await apiFetch<CursorPage<NewReleaseAlbum>>(
    "/api/v1/discover/new-releases?limit=10",
    { auth: false, fetchImpl: mockFetch },
  );

  assert.equal(trending.songs[0]?.title, "Midnight Echo");
  assert.equal(releases.items[0]?.artist.name, "Luna");
  assert.equal(urls.length, 2);
});
