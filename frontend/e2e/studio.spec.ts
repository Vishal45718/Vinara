import { expect, test, type Page } from "@playwright/test";

async function seedSession(page: Page, role: "listener" | "artist" | "admin") {
  await page.route("**/api/v1/users/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "user-1",
        email: `${role}@example.com`,
        display_name: role === "artist" ? "Nova" : "Demo Listener",
        role,
        preferences: { audio_quality: "auto", explicit: true, autoplay: true },
        artist_id: role === "artist" || role === "admin" ? "artist-1" : null,
      }),
    });
  });
  await page.addInitScript((seedRole) => {
    window.sessionStorage.setItem("sonara_access_token", "access-token-1");
    window.localStorage.setItem("sonara_refresh_token", "refresh-token-1");
    window.sessionStorage.setItem("sonara_test_role", seedRole);
  }, role);
}

test("listener is denied access to artist studio", async ({ page }) => {
  await seedSession(page, "listener");
  await page.goto("/studio");
  await expect(page.getByRole("heading", { name: "Artist access required" })).toBeVisible();
});

test("artist upload validates files and completes with processing and READY states", async ({ page }) => {
  await seedSession(page, "artist");

  let listStatus: "UPLOADING" | "PROCESSING" | "READY" | "FAILED" = "UPLOADING";
  let completeCount = 0;
  let putCount = 0;

  await page.route("**/api/v1/artists/me/songs**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items:
          listStatus === "UPLOADING"
            ? []
            : [
                {
                  id: "song-1",
                  title: "Aurora",
                  duration_ms: listStatus === "READY" ? 210_000 : null,
                  explicit: false,
                  genre: "electronic",
                  language: null,
                  release_date: null,
                  artists: [{ id: "artist-1", name: "Nova", role: "primary" }],
                  album: null,
                  liked: false,
                  play_count: 0,
                  status: listStatus,
                  status_reason: listStatus === "FAILED" ? "The audio could not be validated." : null,
                  track_number: null,
                  disc_number: 1,
                  created_at: "2026-12-17T21:00:00Z",
                  updated_at: "2026-12-17T21:01:00Z",
                },
              ],
        next_cursor: null,
      }),
    });
  });

  await page.route("**/api/v1/songs/upload-init", async (route) => {
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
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
    });
  });

  await page.route("http://localhost:9000/**", async (route) => {
    putCount += 1;
    await route.fulfill({ status: 200, body: "" });
  });

  await page.route("**/api/v1/songs/song-1/upload-complete", async (route) => {
    completeCount += 1;
    listStatus = "PROCESSING";
    await route.fulfill({
      status: 202,
      contentType: "application/json",
      body: JSON.stringify({ song_id: "song-1", status: "PROCESSING" }),
    });
  });

  await page.route("**/api/v1/songs/song-1/retry", async (route) => {
    listStatus = "PROCESSING";
    await route.fulfill({
      status: 202,
      contentType: "application/json",
      body: JSON.stringify({ song_id: "song-1", asset_id: "asset-1", status: "PROCESSING" }),
    });
  });

  await page.goto("/studio");
  await expect(page.getByRole("heading", { name: "Artist studio" })).toBeVisible();

  await page.getByLabel("Song title").fill("Aurora");
  await page.getByLabel("Audio file").setInputFiles({
    name: "aurora.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not audio"),
  });
  await expect(page.locator("form").getByRole("alert")).toContainText(
    "Choose an MP3, AAC/M4A, FLAC, WAV, or Ogg/Opus file.",
  );

  await page.getByLabel("Audio file").setInputFiles({
    name: "aurora.mp3",
    mimeType: "audio/mpeg",
    buffer: Buffer.from("fake mp3"),
  });
  await page.getByRole("button", { name: "Start upload" }).click();

  await expect(page.getByText("Processing", { exact: true })).toBeVisible();
  expect(putCount).toBe(1);
  expect(completeCount).toBe(1);

  listStatus = "READY";
  await page.reload();
  await expect(page.getByText("READY", { exact: true })).toBeVisible();

  listStatus = "FAILED";
  await page.reload();
  await expect(page.getByText("The audio could not be validated.")).toBeVisible();
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Processing", { exact: true })).toBeVisible();
});
