import assert from "node:assert/strict";
import test from "node:test";
import {
  followArtist,
  getArtist,
  getArtistSongs,
  getArtistTopSongs,
  listFollowedArtists,
  unfollowArtist,
} from "../artists";
import {
  getAlbum,
  getRelatedAlbums,
  getSong,
  likeSong,
  listLikedSongs,
  unlikeSong,
} from "../catalogue";
import { ApiRequestError } from "../client";
import {
  addSongToPlaylist,
  createPlaylist,
  deletePlaylist,
  getPlaylist,
  listMyPlaylists,
  moveSongInPlaylist,
  removeSongFromPlaylist,
  replacePlaylist,
} from "../playlists";

test("artist and follow endpoints send expected paths and methods", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  const mockFetch: typeof fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = init?.method ?? "GET";
    calls.push({ url, method });

    if (url.endsWith("/artists/art-1")) {
      return new Response(
        JSON.stringify({
          id: "art-1",
          name: "Solstice",
          slug: "solstice",
          bio: "Electronic producer",
          avatar_url: null,
          followers: 12,
          is_followed: false,
          is_verified: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/top-songs")) {
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/artists/art-1/songs")) {
      return new Response(JSON.stringify({ items: [], next_cursor: "cur-2" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/users/me/following")) {
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(null, { status: 204 });
  };

  const artist = await getArtist("art-1", { fetchImpl: mockFetch });
  const top = await getArtistTopSongs("art-1", 5, { fetchImpl: mockFetch });
  const page = await getArtistSongs("art-1", { limit: 10, cursor: "cur-1", fetchImpl: mockFetch });
  await followArtist("art-1", { fetchImpl: mockFetch });
  await unfollowArtist("art-1", { fetchImpl: mockFetch });
  const following = await listFollowedArtists({ limit: 50, fetchImpl: mockFetch });

  assert.equal(artist.name, "Solstice");
  assert.deepEqual(top.items, []);
  assert.equal(page.next_cursor, "cur-2");
  assert.deepEqual(following.items, []);
  assert.deepEqual(
    calls.map((c) => `${c.method} ${new URL(c.url).pathname}${new URL(c.url).search}`),
    [
      "GET /api/v1/artists/art-1",
      "GET /api/v1/artists/art-1/top-songs?limit=5",
      "GET /api/v1/artists/art-1/songs?limit=10&cursor=cur-1",
      "POST /api/v1/artists/art-1/follow",
      "DELETE /api/v1/artists/art-1/follow",
      "GET /api/v1/users/me/following?limit=50",
    ],
  );
});

test("album, song, and like endpoints parse payloads and raise ApiRequestError on 404", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  const mockFetch: typeof fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = init?.method ?? "GET";
    calls.push({ url, method });

    if (url.endsWith("/albums/missing")) {
      return new Response(
        JSON.stringify({ error: { code: "album_not_found", message: "Album not found." } }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.endsWith("/albums/alb-1")) {
      return new Response(
        JSON.stringify({
          id: "alb-1",
          artist_id: "art-1",
          title: "Horizon",
          album_type: "album",
          release_date: "2026-12-01",
          cover_url: null,
          songs: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/albums/alb-1/related")) {
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.endsWith("/songs/song-1")) {
      return new Response(
        JSON.stringify({
          id: "song-1",
          title: "Solaris",
          duration_ms: 195_000,
          explicit: false,
          genre: "electronic",
          language: "en",
          release_date: "2026-12-01",
          artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
          album: { id: "alb-1", title: "Horizon", cover_url: null, track_number: 1 },
          liked: false,
          play_count: 10,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.includes("/users/me/liked-songs")) {
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(null, { status: 204 });
  };

  const album = await getAlbum("alb-1", { fetchImpl: mockFetch });
  const related = await getRelatedAlbums("alb-1", 6, { fetchImpl: mockFetch });
  const song = await getSong("song-1", { fetchImpl: mockFetch });
  await likeSong("song-1", { fetchImpl: mockFetch });
  await unlikeSong("song-1", { fetchImpl: mockFetch });
  const liked = await listLikedSongs({ limit: 25, fetchImpl: mockFetch });

  assert.equal(album.title, "Horizon");
  assert.deepEqual(related.items, []);
  assert.equal(song.title, "Solaris");
  assert.deepEqual(liked.items, []);

  await assert.rejects(
    () => getAlbum("missing", { fetchImpl: mockFetch }),
    (err: unknown) => err instanceof ApiRequestError && err.status === 404 && err.code === "album_not_found",
  );
  assert.equal(calls.length, 7);
});

test("playlist CRUD and song management endpoints send expected payloads", async () => {
  const requests: Array<{ path: string; method: string; body?: string }> = [];
  const mockFetch: typeof fetch = async (input, init) => {
    const url = new URL(typeof input === "string" ? input : input.toString());
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    requests.push({ path: `${url.pathname}${url.search}`, method, body });

    if (method === "GET" && url.pathname === "/api/v1/playlists") {
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "POST" && url.pathname === "/api/v1/playlists") {
      return new Response(
        JSON.stringify({
          id: "pl-1",
          name: "Road trip",
          description: null,
          visibility: "private",
          created_at: "2026-12-17T00:00:00Z",
          updated_at: "2026-12-17T00:00:00Z",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    }
    if (method === "GET" && url.pathname === "/api/v1/playlists/pl-1") {
      return new Response(
        JSON.stringify({
          id: "pl-1",
          name: "Road trip",
          description: null,
          visibility: "private",
          created_at: "2026-12-17T00:00:00Z",
          updated_at: "2026-12-17T00:00:00Z",
          songs: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (method === "PUT" && url.pathname === "/api/v1/playlists/pl-1") {
      return new Response(
        JSON.stringify({
          id: "pl-1",
          name: "Night drive",
          description: "Late hours",
          visibility: "public",
          created_at: "2026-12-17T00:00:00Z",
          updated_at: "2026-12-17T01:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url.pathname.startsWith("/api/v1/playlists/pl-1/songs") && method !== "DELETE") {
      return new Response(
        JSON.stringify({
          song_id: "song-1",
          position: 0,
          added_at: "2026-12-17T01:00:00Z",
        }),
        { status: method === "POST" ? 201 : 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response(null, { status: 204 });
  };

  await listMyPlaylists({ limit: 15, fetchImpl: mockFetch });
  const created = await createPlaylist(
    { name: "Road trip", visibility: "private" },
    { fetchImpl: mockFetch },
  );
  const detail = await getPlaylist(created.id, { fetchImpl: mockFetch });
  const updated = await replacePlaylist(
    created.id,
    { name: "Night drive", description: "Late hours", visibility: "public" },
    { fetchImpl: mockFetch },
  );
  const added = await addSongToPlaylist(created.id, { song_id: "song-1" }, { fetchImpl: mockFetch });
  await moveSongInPlaylist(created.id, "song-1", { position: 0 }, { fetchImpl: mockFetch });
  await removeSongFromPlaylist(created.id, "song-1", { fetchImpl: mockFetch });
  await deletePlaylist(created.id, { fetchImpl: mockFetch });

  assert.equal(detail.name, "Road trip");
  assert.equal(updated.visibility, "public");
  assert.equal(added.song_id, "song-1");
  assert.deepEqual(
    requests.map((r) => `${r.method} ${r.path}`),
    [
      "GET /api/v1/playlists?limit=15",
      "POST /api/v1/playlists",
      "GET /api/v1/playlists/pl-1",
      "PUT /api/v1/playlists/pl-1",
      "POST /api/v1/playlists/pl-1/songs",
      "PATCH /api/v1/playlists/pl-1/songs/song-1",
      "DELETE /api/v1/playlists/pl-1/songs/song-1",
      "DELETE /api/v1/playlists/pl-1",
    ],
  );
});
