import { expect, test } from "@playwright/test";

test("search page queries, filters by type, triggers playback, and handles empty/error states", async ({
  page,
}) => {
  let failNext = false;

  await page.route("**/api/v1/search**", async (route) => {
    if (failNext) {
      failNext = false;
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "server_error", message: "Search unavailable." } }),
      });
      return;
    }

    const url = new URL(route.request().url());
    const q = url.searchParams.get("q") ?? "";
    const type = url.searchParams.get("type") ?? "all";

    if (q === "nomatch") {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ query: q, type, limit: 20, offset: 0, songs: [], artists: [], albums: [] }),
      });
      return;
    }

    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        query: q,
        type,
        limit: 20,
        offset: 0,
        songs:
          type === "all" || type === "songs"
            ? [
                {
                  id: "s-1",
                  title: "Solaris",
                  duration_ms: 210_000,
                  play_count: 50,
                  artist_names: ["Solstice"],
                },
              ]
            : [],
        artists:
          type === "all" || type === "artists"
            ? [{ id: "art-1", name: "Solstice", slug: "solstice" }]
            : [],
        albums:
          type === "all" || type === "albums"
            ? [{ id: "alb-1", title: "Horizon", artist_id: "art-1", artist_name: "Solstice" }]
            : [],
      }),
    });
  });

  await page.goto("/search");
  await expect(page.getByText("Start typing to search")).toBeVisible();

  await page.getByLabel("Songs, artists, albums").fill("sol");
  await expect(page.getByText("Solaris")).toBeVisible();
  await expect(page.getByText("Horizon")).toBeVisible();

  await page.getByRole("button", { name: "Songs", exact: true }).click();
  await expect(page.getByText("Solaris")).toBeVisible();
  await expect(page.getByText("Horizon")).toBeHidden();

  await page.getByRole("button", { name: "Play Solaris" }).click();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Solaris");

  await page.getByLabel("Songs, artists, albums").fill("nomatch");
  await expect(page.getByText('No results for "nomatch"')).toBeVisible();

  failNext = true;
  await page.getByLabel("Songs, artists, albums").fill("retryme");
  await expect(page.getByText("Search unavailable.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("region", { name: "Songs" }).getByText("Solaris")).toBeVisible();
});
