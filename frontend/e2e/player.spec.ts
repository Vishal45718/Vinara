import { execFileSync } from "node:child_process";
import { mkdtemp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join, relative, resolve } from "node:path";
import { expect, test, type Page, type Route } from "@playwright/test";

let fixtureDirectory = "";

test.beforeAll(async () => {
  fixtureDirectory = await mkdtemp(join(tmpdir(), "sonara-hls-"));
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

test("plays generated fMP4 HLS, seeks, caps quality, refreshes URL, and cleans up on navigation", async ({
  page,
}) => {
  const requestedQualities: string[] = [];
  let streamRequests = 0;
  await installFixtureRoutes(page, async (route) => {
    streamRequests += 1;
    const url = new URL(route.request().url());
    requestedQualities.push(url.searchParams.get("quality") ?? "");
    const expiresAt = new Date(Date.now() + (streamRequests === 1 ? 1_000 : 60_000));
    await route.fulfill({
      status: 200,
      headers: corsHeaders(),
      contentType: "application/json",
      body: JSON.stringify({
        song_id: "fixture-song",
        version: 1,
        protocol: "hls",
        manifest_url: "http://localhost:3000/playback-fixture/master.m3u8",
        expires_at: expiresAt.toISOString(),
        qualities: [{ bitrate_kbps: 64 }, { bitrate_kbps: 128 }],
        max_quality_kbps: url.searchParams.get("quality") === "64" ? 64 : 128,
      }),
    });
  });

  await page.goto("/player-test");
  await page.getByLabel("Song ID").fill("fixture-song");
  await page.getByLabel("Access token").fill("playwright-token");
  await page.getByRole("button", { name: "Load and play" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Playback status:" })).toHaveText("Playback status: playing", { timeout: 15_000 });
  await expect(page.getByTestId("current-bitrate")).toContainText("kbps");

  const audio = page.getByLabel("Song audio");
  await expect.poll(() => audio.evaluate((element) => (element as HTMLAudioElement).currentTime)).toBeGreaterThan(0.5);
  const seek = page.locator("main").getByRole("slider", { name: "Seek" });
  await seek.evaluate((element) => {
    const slider = element as HTMLInputElement;
    slider.value = "5";
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    slider.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await expect.poll(() => audio.evaluate((element) => (element as HTMLAudioElement).currentTime)).toBeGreaterThan(4.5);

  await expect.poll(() => streamRequests).toBeGreaterThanOrEqual(2);
  await page.getByLabel("Maximum quality").selectOption("64");
  await expect(page.getByTestId("quality-cap")).toContainText("64 kbps");
  await expect.poll(() => requestedQualities.includes("64")).toBe(true);
  await expect(page.getByTestId("current-bitrate")).toContainText("64 kbps");

  await page.getByRole("link", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/search$/);
  await expect(page.getByLabel("Song audio")).toHaveCount(0);
});

test("surfaces stream API errors to the player harness", async ({ page }) => {
  await page.route("**/api/v1/songs/*/stream*", async (route) => {
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders() });
      return;
    }
    await route.fulfill({
      status: 409,
      headers: corsHeaders(),
      contentType: "application/json",
      body: JSON.stringify({
        error: {
          code: "song_not_ready",
          message: "This song is not ready to play.",
          request_id: null,
          details: null,
        },
      }),
    });
  });

  await page.goto("/player-test");
  await page.getByLabel("Song ID").fill("not-ready");
  await page.getByLabel("Access token").fill("playwright-token");
  await page.getByRole("button", { name: "Load and play" }).click();
  await expect(page.locator("main").getByRole("alert")).toHaveText("This song is not ready to play.");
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

async function installFixtureRoutes(
  page: Page,
  respondToStream: (route: Route) => Promise<void>,
): Promise<void> {
  await page.route("**/api/v1/songs/*/stream*", async (route) => {
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: corsHeaders() });
      return;
    }
    const authorization = route.request().headers().authorization;
    expect(authorization).toBe("Bearer playwright-token");
    await respondToStream(route);
  });
  await page.route("**/playback-fixture/**", async (route) => {
    const pathname = decodeURIComponent(new URL(route.request().url()).pathname);
    const requestedFile = resolve(fixtureDirectory, pathname.replace(/^\/playback-fixture\//, ""));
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

function corsHeaders(): Record<string, string> {
  return {
    "Access-Control-Allow-Origin": "http://localhost:3000",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization",
  };
}
