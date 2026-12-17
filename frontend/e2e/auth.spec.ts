import { expect, test } from "@playwright/test";

const USER_ME = {
  id: "user-1",
  email: "listener@example.com",
  display_name: "Demo Listener",
  role: "listener",
  preferences: { audio_quality: "auto", explicit: true, autoplay: true },
  artist_id: null,
};

test("login validation, API error display, authenticated sidebar, and logout", async ({ page }) => {
  await page.route("**/api/v1/auth/login", async (route) => {
    const body = route.request().postDataJSON() as { email: string; password: string };
    if (body.password === "wrong-password") {
      await route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "invalid_credentials", message: "Invalid email or password." },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: "access-1",
        refresh_token: "refresh-1",
        token_type: "bearer",
        expires_in: 900,
        user: USER_ME,
      }),
    });
  });

  await page.route("**/api/v1/users/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(USER_ME),
    });
  });

  await page.route("**/api/v1/auth/logout", async (route) => {
    await route.fulfill({ status: 204, body: "" });
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill("listener@example.com");
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText("Invalid email or password.");

  await page.getByLabel("Password").fill("Str0ngPass!123");
  await page.getByRole("button", { name: "Log in" }).click();
  await page.waitForURL("**/");

  await expect(page.getByTestId("sidebar-user")).toHaveText("Demo Listener");
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("link", { name: "Log in" })).toBeVisible();
});

test("register validation enforces 10+ character password and creates session", async ({ page }) => {
  await page.route("**/api/v1/auth/register", async (route) => {
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        access_token: "access-2",
        refresh_token: "refresh-2",
        token_type: "bearer",
        expires_in: 900,
        user: { ...USER_ME, display_name: "New Fan" },
      }),
    });
  });

  await page.goto("/register");
  await page.getByLabel("Display name").fill("New Fan");
  await page.getByLabel("Email").fill("newfan@example.com");
  await page.getByLabel("Password").fill("short");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText(
    "Password must be at least 10 characters.",
  );

  await page.getByLabel("Password").fill("Str0ngPass!123");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL("**/");
  await expect(page.getByTestId("sidebar-user")).toHaveText("New Fan");
});
