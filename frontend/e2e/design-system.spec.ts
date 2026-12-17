import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

function collectTsxFiles(dir: string): string[] {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const files: string[] = [];
  for (const entry of entries) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      files.push(...collectTsxFiles(fullPath));
    } else if (entry.name.endsWith(".tsx") || entry.name.endsWith(".ts")) {
      files.push(fullPath);
    }
  }
  return files;
}

test("components use semantic tokens with no hardcoded hex colors", () => {
  const componentsDir = path.resolve(process.cwd(), "src/components");
  const files = collectTsxFiles(componentsDir);
  expect(files.length).toBeGreaterThan(0);

  for (const file of files) {
    const content = fs.readFileSync(file, "utf8");
    expect(content, `Hardcoded hex color found in ${file}`).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  }
});

test("responsive layout shows mobile nav at 375px and sidebar at 768px/1280px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Mobile" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeHidden();

  await page.setViewportSize({ width: 768, height: 1024 });
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Mobile" })).toBeHidden();

  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Mobile" })).toBeHidden();
});
