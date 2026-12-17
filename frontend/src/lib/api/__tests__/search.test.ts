import assert from "node:assert/strict";
import test from "node:test";
import { searchCatalog } from "../search";
import type { SearchResponse } from "../types";

test("searchCatalog encodes query, type, limit, and offset and parses hits", async () => {
  let requestedUrl = "";
  const mockFetch: typeof fetch = async (input) => {
    requestedUrl = typeof input === "string" ? input : input.toString();
    const payload: SearchResponse = {
      query: "midnight",
      type: "songs",
      limit: 10,
      offset: 20,
      songs: [
        {
          id: "s1",
          title: "Midnight Echo",
          duration_ms: 195_000,
          play_count: 15,
          artist_names: ["Luna"],
        },
      ],
      artists: [],
      albums: [],
    };
    return new Response(JSON.stringify(payload), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const res = await searchCatalog({
    q: "midnight",
    type: "songs",
    limit: 10,
    offset: 20,
    fetchImpl: mockFetch,
  });

  assert.match(requestedUrl, /\/api\/v1\/search\?q=midnight&type=songs&limit=10&offset=20$/);
  assert.equal(res.songs[0]?.title, "Midnight Echo");
});
