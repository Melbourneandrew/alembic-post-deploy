import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: "chrome" });
try {
  const page = await browser.newPage();
  const base = "http://127.0.0.1:40119/alembic-post-deploy/";
  const errors = [];
  page.on("pageerror", (err) => errors.push(String(err)));
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.url());
  });
  for (const width of [1360, 390]) {
    await page.setViewportSize({ width, height: 870 });
    await page.goto(base, { waitUntil: "networkidle" });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.getByRole("button", { name: "Search manual" }).click();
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
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
