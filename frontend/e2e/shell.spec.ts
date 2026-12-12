import { expect, test } from "@playwright/test";

test("app shell shows navigation and the persistent player", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toContainText("Nothing playing");
});

test("player stays mounted when navigating between pages", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/search$/);
  await expect(page.getByRole("heading", { name: "Search", exact: true })).toBeVisible();
  await expect(page.getByRole("contentinfo", { name: "Player" })).toBeVisible();
});

test("auth pages render outside the app shell", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Log in" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Primary" })).toHaveCount(0);
});

test("player controls (shuffle, repeat, mute) persist across route changes", async ({ page }) => {
  await page.goto("/");
  const player = page.getByRole("contentinfo", { name: "Player" });

  await player.getByRole("button", { name: "Shuffle" }).click();
  await expect(player.getByRole("button", { name: "Shuffle" })).toHaveAttribute("aria-pressed", "true");

  await player.getByRole("button", { name: "Repeat: off" }).click();
  await expect(player.getByRole("button", { name: "Repeat: all" })).toBeVisible();

  await player.getByRole("button", { name: "Mute" }).click();
  await expect(player.getByRole("button", { name: "Unmute" })).toBeVisible();

  await page.getByRole("link", { name: "Search" }).click();
  await expect(page).toHaveURL(/\/search$/);
  await expect(player.getByRole("button", { name: "Shuffle" })).toHaveAttribute("aria-pressed", "true");
  await expect(player.getByRole("button", { name: "Repeat: all" })).toBeVisible();
  await expect(player.getByRole("button", { name: "Unmute" })).toBeVisible();
});
