import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome" });
try {
  const page = await browser.newPage({
    permissions: ["clipboard-read", "clipboard-write"],
  });
  const base = "http://127.0.0.1:40119/alembic-post-deploy/";
  const errors = [];
  page.on("pageerror", (err) => errors.push(String(err)));
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.url());
  });
  for (const width of [1360, 390]) {
    await page.setViewportSize({ width, height: 870 });
    for (const colorScheme of ["light", "dark"]) {
      await page.emulateMedia({ colorScheme });
      await page.goto(base, { waitUntil: "networkidle" });
      assert(
        await page.evaluate(
          () =>
            document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll("pre")].every(
              (el) => el.scrollWidth <= el.clientWidth,
            ),
        ),
      );
      if (process.env.SCREENSHOTS)
        await page.screenshot({
          path:
            process.env.SCREENSHOTS +
            "/docs-" +
            width +
            "-" +
            colorScheme +
            ".png",
        });
      await page
        .getByRole("button", { name: "Copy", exact: true })
        .first()
        .click();
      assert.equal(
        await page.evaluate(() => navigator.clipboard.readText()),
        await page.locator("pre").first().textContent(),
      );
      await page.getByRole("heading", { name: "Add a Post-Deploy Step" }).waitFor();
      await page.getByRole("link", { name: "Why?", exact: true }).click();
      await page.waitForURL(base + "why/**", { timeout: 4000 });
      assert.equal(await page.locator('article a[href^="https://docs.github.com/"]').count(), 1);
      await page.getByRole("button", { name: "Search docs" }).click();
      await page.getByRole("searchbox").fill("downgrades");
      await page
        .locator('dialog a[href*="recovery"]')
        .first()
        .click({ timeout: 4000 });
      await page.waitForURL(base + "recovery/**", { timeout: 4000 });
      await page.reload();
      await page
        .locator("h1")
        .filter({ hasText: "Recovery" })
        .waitFor({ timeout: 4000 });
    }
  }
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
