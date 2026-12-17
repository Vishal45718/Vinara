import { execFileSync } from "node:child_process";
import { mkdtemp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

let fixtureDirectory = "";

test.beforeAll(async () => {
  fixtureDirectory = await mkdtemp(join(tmpdir(), "sonara-player-ui-"));
  await createVariant("low", 64);
  await createVariant("high", 128);
  await writeFile(
    join(fixtureDirectory, "master.m3u8"),
    [
      "#EXTM3U",
      "#EXT-X-VERSION:7",
      '#EXT-X-STREAM-INF:BANDWIDTH=64000,AVERAGE-BANDWIDTH=64000,CODECS="opus"',
      "low/index.m3u8",
      '#EXT-X-STREAM-INF:BANDWIDTH=128000,AVERAGE-BANDWIDTH=128000,CODECS="opus"',
      "high/index.m3u8",
      "",
    ].join("\n"),
  );
});

test.afterAll(async () => {
  if (fixtureDirectory) await rm(fixtureDirectory, { recursive: true, force: true });
});

async function seedSession(page: Page) {
  await page.route("**/api/v1/users/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "user-1",
        email: "listener@example.com",
        display_name: "Demo Listener",
        role: "listener",
        preferences: { audio_quality: "auto", explicit: true, autoplay: true },
        artist_id: null,
      }),
    });
  });

  await page.addInitScript(() => {
    window.sessionStorage.setItem("sonara_access_token", "access-token-1");
    window.localStorage.setItem("sonara_refresh_token", "refresh-token-1");
  });
}

async function mockHomeFeed(page: Page) {
  await page.route("**/api/v1/discover/new-releases**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], next_cursor: null }),
    });
  });

  await page.route("**/api/v1/trending**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        window: "7d",
        songs: [
          {
            song_id: "11111111-1111-4111-8111-111111111111",
            title: "First Pulse",
            duration_ms: 12_000,
            valid_plays: 80,
            artist_names: ["Solstice"],
          },
          {
            song_id: "22222222-2222-4222-8222-222222222222",
            title: "Second Pulse",
            duration_ms: 12_000,
            valid_plays: 60,
            artist_names: ["Solstice"],
          },
        ],
      }),
    });
  });
}

async function installHlsFixtureRoutes(
  page: Page,
  onStream?: (quality: string) => void,
) {
  await page.route("**/api/v1/songs/*/stream*", async (route) => {
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders() });
      return;
    }
    const url = new URL(route.request().url());
    const songId = url.pathname.split("/").slice(-2)[0] ?? "";
    const quality = url.searchParams.get("quality") ?? "auto";
    onStream?.(quality);

    await route.fulfill({
      status: 200,
      headers: corsHeaders(),
      contentType: "application/json",
      body: JSON.stringify({
        song_id: songId,
        version: 2,
        protocol: "hls",
        manifest_url: "http://localhost:3000/player-ui-fixture/master.m3u8",
        expires_at: new Date(Date.now() + 120_000).toISOString(),
        qualities: [{ bitrate_kbps: 64 }, { bitrate_kbps: 128 }],
        max_quality_kbps: quality === "64" ? 64 : 128,
      }),
    });
  });

  await page.route("**/player-ui-fixture/**", async (route) => {
    const pathname = decodeURIComponent(new URL(route.request().url()).pathname);
    const requestedFile = resolve(fixtureDirectory, pathname.replace(/^\/player-ui-fixture\//, ""));
    expect(relative(fixtureDirectory, requestedFile).startsWith("..")).toBe(false);
    const body = await readFile(requestedFile);
    const contentType = requestedFile.endsWith(".m3u8")
      ? "application/vnd.apple.mpegurl"
      : requestedFile.endsWith(".mp4")
        ? "video/mp4"
        : "video/iso.segment";
    await route.fulfill({ status: 200, contentType, body });
  });
}

test("persistent player plays across navigation, handles keyboard/quality/queue controls, and emits playback events", async ({
  page,
}) => {
  await seedSession(page);
  await mockHomeFeed(page);

  const requestedQualities: string[] = [];
  const emittedEvents: Array<{ song_id: string; event_type: string; version: number }> = [];

  await installHlsFixtureRoutes(page, (q) => requestedQualities.push(q));

  await page.route("**/api/v1/playback/events", async (route) => {
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders() });
      return;
    }
    const body = route.request().postDataJSON() as {
      events: Array<{ song_id: string; event_type: string; version: number }>;
    };
    emittedEvents.push(...body.events);
    await route.fulfill({
      status: 202,
      headers: corsHeaders(),
      contentType: "application/json",
      body: JSON.stringify({ accepted: body.events.length, duplicates: 0, rejected: [] }),
    });
  });

  await page.goto("/");
  const player = page.getByRole("contentinfo", { name: "Player" });
  const audio = player.getByLabel("Persistent player audio");

  await page.getByRole("button", { name: "Play First Pulse" }).click();
  await expect(player).toContainText("First Pulse");
  await expect(player.getByRole("button", { name: "Pause" })).toBeVisible({ timeout: 15_000 });
  await expect.poll(() => audio.evaluate((el) => (el as HTMLAudioElement).currentTime)).toBeGreaterThan(0.2);

  await expect.poll(() =>
    emittedEvents.some(
      (ev) =>
        ev.song_id === "11111111-1111-4111-8111-111111111111" &&
        ev.event_type === "start" &&
        ev.version === 2,
    ),
  ).toBe(true);

  // Global keyboard shortcuts: Space toggles play/pause, m toggles mute.
  await page.locator("main").click();
  await page.keyboard.press("Space");
  await expect(player.getByRole("button", { name: "Play" })).toBeVisible();
  await page.keyboard.press("Space");
  await expect(player.getByRole("button", { name: "Pause" })).toBeVisible();

  await page.keyboard.press("m");
  await expect(player.getByRole("button", { name: "Unmute" })).toBeVisible();
  await page.keyboard.press("m");
  await expect(player.getByRole("button", { name: "Mute" })).toBeVisible();

  // Quality cap change hits /stream?quality=64 and updates bitrate.
  await player.getByLabel("Audio quality").selectOption("64");
  await expect.poll(() => requestedQualities.includes("64")).toBe(true);
  await expect(player.getByTestId("player-bitrate")).toContainText("64 kbps");

  // Playback persists across route navigation.
  const timeBeforeNav = await audio.evaluate((el) => (el as HTMLAudioElement).currentTime);
  await page.getByRole("link", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/search$/);
  await expect(player).toContainText("First Pulse");
  await expect(player.getByRole("button", { name: "Pause" })).toBeVisible();
  await expect
    .poll(() => audio.evaluate((el) => (el as HTMLAudioElement).currentTime))
    .toBeGreaterThanOrEqual(timeBeforeNav);

  // Queue drawer inspection, reorder, jump, remove, and clear.
  await player.getByRole("button", { name: "Queue" }).click();
  const queuePanel = page.getByRole("region", { name: "Playback queue" });
  await expect(queuePanel).toBeVisible();
  await expect(queuePanel).toContainText("First Pulse");
  await expect(queuePanel).toContainText("Second Pulse");

  await queuePanel.getByRole("button", { name: "Move Second Pulse up in queue" }).click();
  await queuePanel.getByRole("button", { name: "Play Second Pulse from queue" }).click();
  await expect(player).toContainText("Second Pulse");

  await expect.poll(() =>
    emittedEvents.some(
      (ev) => ev.song_id === "11111111-1111-4111-8111-111111111111" && ev.event_type === "skip",
    ),
  ).toBe(true);
  await expect.poll(() =>
    emittedEvents.some(
      (ev) => ev.song_id === "22222222-2222-4222-8222-222222222222" && ev.event_type === "start",
    ),
  ).toBe(true);

  await queuePanel.getByRole("button", { name: "Remove First Pulse from queue" }).click();
  await expect(player.getByRole("button", { name: "Queue" })).toContainText("Queue (1)");

  await queuePanel.getByRole("button", { name: "Clear queue" }).click();
  await expect(queuePanel).toContainText("Your queue is empty");
  await expect(player).toContainText("Nothing playing");
  await expect.poll(() =>
    emittedEvents.some(
      (ev) => ev.song_id === "22222222-2222-4222-8222-222222222222" && ev.event_type === "stop",
    ),
  ).toBe(true);
});

test("player bar surfaces stream errors, retries playback, and dismisses alerts", async ({ page }) => {
  await seedSession(page);
  await mockHomeFeed(page);

  let failFirstStream = true;
  await page.route("**/api/v1/songs/*/stream*", async (route) => {
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders() });
      return;
    }
    if (failFirstStream) {
      failFirstStream = false;
      await route.fulfill({
        status: 409,
        headers: corsHeaders(),
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "song_not_ready", message: "This song is not ready yet." },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 500,
      headers: corsHeaders(),
      contentType: "application/json",
      body: JSON.stringify({
        error: { code: "server_error", message: "Stream service offline." },
      }),
    });
  });

  await page.goto("/");
  const player = page.getByRole("contentinfo", { name: "Player" });

  await page.getByRole("button", { name: "Play First Pulse" }).click();
  await expect(player.getByRole("alert")).toContainText("This song is not ready yet.");

  await player.getByRole("button", { name: "Retry" }).click();
  await expect(player.getByRole("alert")).toContainText("Stream service offline.");

  await player.getByRole("button", { name: "Dismiss playback error" }).click();
  await expect(player.getByRole("alert")).toHaveCount(0);
});

async function createVariant(name: string, bitrateKbps: number): Promise<void> {
  const directory = join(fixtureDirectory, name);
  await mkdir(directory, { recursive: true });
  execFileSync(
    "ffmpeg",
    [
      "-y",
      "-hide_banner",
      "-loglevel",
      "error",
      "-f",
      "lavfi",
      "-i",
      "sine=frequency=440:sample_rate=44100:duration=12",
      "-map",
      "0:a:0",
      "-c:a",
      "libopus",
      "-b:a",
      `${bitrateKbps}k`,
      "-ac",
      "2",
      "-ar",
      "48000",
      "-f",
      "hls",
      "-hls_time",
      "2",
      "-hls_playlist_type",
      "vod",
      "-hls_segment_type",
      "fmp4",
      "-hls_fmp4_init_filename",
      "init.mp4",
      "-hls_segment_filename",
      join(directory, "segment_%03d.m4s"),
      join(directory, "index.m3u8"),
    ],
    { stdio: "inherit" },
  );
}

function corsHeaders(): Record<string, string> {
  return {
    "Access-Control-Allow-Origin": "http://localhost:3000",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type",
  };
}
