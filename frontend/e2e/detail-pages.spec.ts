import { expect, test, type Page } from "@playwright/test";

const USER_ME = {
  id: "user-1",
  email: "listener@example.com",
  display_name: "Demo Listener",
  role: "listener",
  preferences: { audio_quality: "auto", explicit: true, autoplay: true },
  artist_id: null,
};

async function seedSession(page: Page) {
  await page.route("**/api/v1/users/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(USER_ME),
    });
  });

  await page.addInitScript(() => {
    window.sessionStorage.setItem("sonara_access_token", "access-token-1");
    window.localStorage.setItem("sonara_refresh_token", "refresh-token-1");
  });
}

test("artist page renders metadata, plays queue, persists follow across reload, and rolls back failed like", async ({
  page,
}) => {
  await seedSession(page);

  let followed = false;
  let followers = 14;
  let failLike = true;
  const likedSongs = new Set<string>();

  await page.route("**/api/v1/users/me/following**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: followed
          ? [{ artist_id: "art-1", followed_at: "2026-12-17T00:00:00Z", is_followed: true }]
          : [],
        next_cursor: null,
      }),
    });
  });

  await page.route("**/api/v1/users/me/liked-songs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: Array.from(likedSongs).map((songId) => ({
          song_id: songId,
          liked_at: "2026-12-17T00:00:00Z",
          liked: true,
        })),
        next_cursor: null,
      }),
    });
  });

  await page.route("**/api/v1/artists/art-1", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "art-1",
        name: "Solstice",
        slug: "solstice",
        bio: "Ambient electronic producer.",
        avatar_url: null,
        followers,
        is_followed: followed,
        is_verified: true,
      }),
    });
  });

  await page.route("**/api/v1/artists/art-1/follow", async (route) => {
    if (route.request().method() === "POST") {
      if (!followed) {
        followed = true;
        followers += 1;
      }
    } else if (route.request().method() === "DELETE") {
      if (followed) {
        followed = false;
        followers -= 1;
      }
    }
    await route.fulfill({ status: 204, body: "" });
  });

  const sampleSong = {
    id: "song-1",
    title: "Solaris",
    duration_ms: 210_000,
    explicit: true,
    genre: "electronic",
    language: "en",
    release_date: "2026-12-01",
    artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
    album: { id: "alb-1", title: "Horizon", cover_url: null, track_number: 1 },
    liked: false,
    play_count: 320,
  };

  await page.route("**/api/v1/artists/art-1/top-songs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [sampleSong] }),
    });
  });

  await page.route("**/api/v1/artists/art-1/songs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [sampleSong], next_cursor: null }),
    });
  });

  await page.route("**/api/v1/songs/song-1/like", async (route) => {
    if (failLike) {
      failLike = false;
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "server_error", message: "Like service failed." } }),
      });
      return;
    }
    if (route.request().method() === "POST") {
      likedSongs.add("song-1");
    } else {
      likedSongs.delete("song-1");
    }
    await route.fulfill({ status: 204, body: "" });
  });

  await page.goto("/artists/art-1");
  await expect(page.getByRole("heading", { name: "Solstice" })).toBeVisible();
  await expect(page.getByText("Verified")).toBeVisible();
  await expect(page.getByTestId("artist-followers")).toHaveText("14");

  await page.getByRole("button", { name: "Follow", exact: true }).click();
  await expect(page.getByRole("button", { name: "Following", exact: true })).toBeVisible();
  await expect(page.getByTestId("artist-followers")).toHaveText("15");

  await page.reload();
  await expect(page.getByRole("button", { name: "Following", exact: true })).toBeVisible();
  await expect(page.getByTestId("artist-followers")).toHaveText("15");

  const topSongsSection = page.getByRole("region", { name: "Popular" });
  await topSongsSection.getByRole("button", { name: "Like Solaris" }).click();
  await expect(page.locator("main").getByRole("status")).toContainText("Like service failed.");
  await expect(topSongsSection.getByRole("button", { name: "Like Solaris" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );

  await topSongsSection.getByRole("button", { name: "Like Solaris" }).click();
  await expect(topSongsSection.getByRole("button", { name: "Unlike Solaris" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  await page.reload();
  await expect(
    page.getByRole("region", { name: "Popular" }).getByRole("button", { name: "Unlike Solaris" }),
  ).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: "Play top songs" }).click();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Solaris");
});

test("artist page renders 404 not-found state", async ({ page }) => {
  await page.route("**/api/v1/artists/missing-artist", async (route) => {
    await route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ error: { code: "artist_not_found", message: "Artist not found." } }),
    });
  });
  await page.route("**/api/v1/artists/missing-artist/top-songs**", async (route) => {
    await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  });
  await page.route("**/api/v1/artists/missing-artist/songs**", async (route) => {
    await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  });

  await page.goto("/artists/missing-artist");
  await expect(page.getByRole("heading", { name: "Artist not found" })).toBeVisible();
});

test("album page shows metadata, tracks, playback trigger, related albums, and error retry", async ({
  page,
}) => {
  let failAlbumOnce = true;

  await page.route("**/api/v1/albums/alb-1", async (route) => {
    if (failAlbumOnce) {
      failAlbumOnce = false;
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "server_error", message: "Album unavailable." } }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "alb-1",
        artist_id: "art-1",
        title: "Horizon",
        album_type: "album",
        release_date: "2026-12-01",
        cover_url: null,
        songs: [
          {
            id: "song-1",
            title: "Dawn",
            track_number: 1,
            disc_number: 1,
            duration_ms: 190_000,
            explicit: false,
            artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
            liked: false,
            play_count: 50,
          },
          {
            id: "song-2",
            title: "Dusk",
            track_number: 2,
            disc_number: 1,
            duration_ms: 210_000,
            explicit: false,
            artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
            liked: false,
            play_count: 35,
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/artists/art-1", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "art-1",
        name: "Solstice",
        slug: "solstice",
        bio: null,
        avatar_url: null,
        followers: 0,
        is_followed: false,
        is_verified: false,
      }),
    });
  });

  await page.route("**/api/v1/albums/alb-1/related**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "alb-2",
            title: "Afterglow",
            album_type: "ep",
            release_date: "2025-11-15",
            cover_url: null,
            artist: { id: "art-1", name: "Solstice" },
          },
        ],
      }),
    });
  });

  await page.goto("/albums/alb-1");
  await expect(page.getByText("Album unavailable.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();

  await expect(page.getByRole("heading", { name: "Horizon" })).toBeVisible();
  await expect(page.getByText("Dawn")).toBeVisible();
  await expect(page.getByText("Afterglow")).toBeVisible();

  await page.getByRole("button", { name: "Play Dusk" }).click();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Dusk");
});

test("playlists flow creates, edits, adds/reorders/removes songs, persists across reload, and hides private playlists", async ({
  page,
}) => {
  await seedSession(page);

  const playlists = new Map<
    string,
    {
      id: string;
      name: string;
      description: string | null;
      visibility: "private" | "unlisted" | "public";
      created_at: string;
      updated_at: string;
      songs: Array<{ song_id: string; position: number; added_at: string }>;
    }
  >();

  const songsById: Record<
    string,
    {
      id: string;
      title: string;
      duration_ms: number;
      explicit: boolean;
      genre: string;
      language: string;
      release_date: string;
      artists: Array<{ id: string; name: string; role: "primary" }>;
      album: null;
      liked: boolean;
      play_count: number;
    }
  > = {
    "song-1": {
      id: "song-1",
      title: "First Track",
      duration_ms: 180_000,
      explicit: false,
      genre: "electronic",
      language: "en",
      release_date: "2026-12-01",
      artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
      album: null,
      liked: false,
      play_count: 10,
    },
    "song-2": {
      id: "song-2",
      title: "Second Track",
      duration_ms: 200_000,
      explicit: false,
      genre: "electronic",
      language: "en",
      release_date: "2026-12-02",
      artists: [{ id: "art-1", name: "Solstice", role: "primary" }],
      album: null,
      liked: false,
      play_count: 12,
    },
  };

  await page.route("**/api/v1/users/me/liked-songs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], next_cursor: null }),
    });
  });

  await page.route("**/api/v1/search**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        query: "track",
        type: "songs",
        limit: 8,
        offset: 0,
        songs: [
          {
            id: "song-1",
            title: "First Track",
            duration_ms: 180_000,
            play_count: 10,
            artist_names: ["Solstice"],
          },
          {
            id: "song-2",
            title: "Second Track",
            duration_ms: 200_000,
            play_count: 12,
            artist_names: ["Solstice"],
          },
        ],
        artists: [],
        albums: [],
      }),
    });
  });

  await page.route("**/api/v1/songs/*", async (route) => {
    const songId = route.request().url().split("/").pop() ?? "";
    const song = songsById[songId];
    if (!song) {
      await route.fulfill({ status: 404, body: JSON.stringify({ error: { code: "song_not_found", message: "Not found" } }) });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(song),
    });
  });

  await page.route(/\/api\/v1\/playlists(\/|\?|$)/, async (route) => {
    const url = new URL(route.request().url());
    const pathname = url.pathname;
    const method = route.request().method();

    if (pathname === "/api/v1/playlists") {
      if (method === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: Array.from(playlists.values()).map(({ songs: _songs, ...meta }) => meta),
            next_cursor: null,
          }),
        });
        return;
      }
      if (method === "POST") {
        const payload = route.request().postDataJSON() as {
          name: string;
          description?: string | null;
          visibility?: "private" | "unlisted" | "public";
        };
        const created = {
          id: "pl-1",
          name: payload.name,
          description: payload.description ?? null,
          visibility: payload.visibility ?? "private",
          created_at: "2026-12-17T00:00:00Z",
          updated_at: "2026-12-17T00:00:00Z",
          songs: [],
        };
        playlists.set(created.id, created);
        const { songs: _songs, ...meta } = created;
        await route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify(meta),
        });
        return;
      }
    }

    const songItemMatch = pathname.match(/^\/api\/v1\/playlists\/([^/]+)\/songs\/([^/]+)$/);
    if (songItemMatch) {
      const plId = songItemMatch[1] ?? "";
      const songId = songItemMatch[2] ?? "";
      const pl = playlists.get(plId);
      if (!pl) {
        await route.fulfill({ status: 404, body: "{}" });
        return;
      }
      if (method === "PATCH") {
        const { position } = route.request().postDataJSON() as { position: number };
        const idx = pl.songs.findIndex((s) => s.song_id === songId);
        const [moved] = pl.songs.splice(idx, 1);
        if (moved) {
          pl.songs.splice(position, 0, moved);
          pl.songs.forEach((item, i) => {
            item.position = i;
          });
        }
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(pl.songs[position]),
        });
        return;
      }
      if (method === "DELETE") {
        pl.songs = pl.songs
          .filter((s) => s.song_id !== songId)
          .map((item, i) => ({ ...item, position: i }));
        await route.fulfill({ status: 204, body: "" });
        return;
      }
    }

    const songsCollectionMatch = pathname.match(/^\/api\/v1\/playlists\/([^/]+)\/songs$/);
    if (songsCollectionMatch && method === "POST") {
      const plId = songsCollectionMatch[1] ?? "";
      const pl = playlists.get(plId);
      if (!pl) {
        await route.fulfill({ status: 404, body: "{}" });
        return;
      }
      const { song_id } = route.request().postDataJSON() as { song_id: string };
      const entry = {
        song_id,
        position: pl.songs.length,
        added_at: "2026-12-17T00:05:00Z",
      };
      pl.songs.push(entry);
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(entry),
      });
      return;
    }

    const plMatch = pathname.match(/^\/api\/v1\/playlists\/([^/]+)$/);
    if (plMatch) {
      const plId = plMatch[1] ?? "";
      const pl = playlists.get(plId);
      if (!pl) {
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({
            error: { code: "playlist_not_found", message: "Playlist not found." },
          }),
        });
        return;
      }
      if (method === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(pl),
        });
        return;
      }
      if (method === "PUT") {
        const payload = route.request().postDataJSON() as {
          name: string;
          description: string | null;
          visibility: "private" | "unlisted" | "public";
        };
        pl.name = payload.name;
        pl.description = payload.description;
        pl.visibility = payload.visibility;
        const { songs: _songs, ...meta } = pl;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(meta),
        });
        return;
      }
      if (method === "DELETE") {
        playlists.delete(plId);
        await route.fulfill({ status: 204, body: "" });
        return;
      }
    }

    await route.fulfill({ status: 404, body: "{}" });
  });

  await page.goto("/playlists");
  await expect(page.getByText("You have no playlists")).toBeVisible();

  await page.getByRole("button", { name: "Create playlist" }).first().click();
  await page.getByLabel("Name").fill("Road trip");
  await page.getByLabel("Description").fill("Highway synth");
  await page.getByLabel("Visibility").selectOption("public");
  await page.getByRole("button", { name: "Create", exact: true }).click();

  await page.getByRole("link", { name: /Road trip/ }).click();
  await expect(page).toHaveURL(/\/playlists\/pl-1$/, { timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Road trip" })).toBeVisible();
  await expect(page.getByText("This playlist is empty")).toBeVisible();

  await page.getByLabel("Find a song").fill("track");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("button", { name: "Add First Track to playlist" }).click();
  await page.getByRole("button", { name: "Add Second Track to playlist" }).click();

  await expect(page.getByRole("button", { name: "Play First Track" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Play Second Track" })).toBeVisible();

  await page.getByRole("button", { name: "Move Second Track up" }).click();
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Name").fill("Night drive");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("heading", { name: "Night drive" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { name: "Night drive" })).toBeVisible();
  const trackListItems = page.locator("section[aria-labelledby='playlist-tracks-heading'] li");
  await expect(trackListItems.nth(0)).toContainText("Second Track");
  await expect(trackListItems.nth(1)).toContainText("First Track");

  await page.getByRole("button", { name: "Play playlist" }).click();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Second Track");

  await page.getByRole("button", { name: "Remove First Track" }).click();
  await expect(trackListItems).toHaveCount(1);

  await page.getByRole("button", { name: "Delete playlist" }).click();
  await page.getByRole("button", { name: "Confirm delete" }).click();
  await expect(page).toHaveURL(/\/playlists$/);

  // Private playlist belonging to another user returns 404 -> not-found UI.
  await page.goto("/playlists/private-other-user");
  await expect(page.getByRole("heading", { name: "Playlist not found" })).toBeVisible();
});
