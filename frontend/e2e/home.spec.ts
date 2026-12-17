import { expect, test } from "@playwright/test";

test("home page renders new releases, trending songs, window switch, and player queue trigger", async ({
  page,
}) => {
  await page.route("**/api/v1/discover/new-releases**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: "alb-1",
            title: "Horizon",
            album_type: "album",
            release_date: "2026-12-10",
            cover_url: null,
            artist: { id: "art-1", name: "Solstice" },
          },
        ],
        next_cursor: null,
      }),
    });
  });

  await page.route("**/api/v1/trending**", async (route) => {
    const url = new URL(route.request().url());
    const win = url.searchParams.get("window") ?? "7d";
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        window: win,
        songs: [
          {
            song_id: "song-1",
            title: win === "1d" ? "Today Hit" : "Weekly Hit",
            duration_ms: 185_000,
            valid_plays: 120,
            artist_names: ["Solstice"],
          },
        ],
      }),
    });
  });

  await page.goto("/");
  await expect(page.getByText("Horizon")).toBeVisible();
  await expect(page.getByText("Weekly Hit")).toBeVisible();

  await page.getByRole("button", { name: "Today" }).click();
  await expect(page.getByText("Today Hit")).toBeVisible();

  await page.getByRole("button", { name: "Play Today Hit" }).click();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Today Hit");
});

test("home page shows error alert and retries on API failure", async ({ page }) => {
  let attempt = 0;
  await page.route("**/api/v1/discover/new-releases**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [], next_cursor: null }),
    });
  });
  await page.route("**/api/v1/trending**", async (route) => {
    attempt += 1;
    if (attempt === 1) {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "server_error", message: "Feed unavailable." } }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ window: "7d", songs: [] }),
    });
  });

  await page.goto("/");
  await expect(page.getByText("Feed unavailable.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("No trending songs yet")).toBeVisible();
});
