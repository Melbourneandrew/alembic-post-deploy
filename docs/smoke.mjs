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
  await page.goto(base);
  const image = "https://melbourneandrew.github.io/alembic-post-deploy/social.png";
  for (const selector of ['meta[property="og:image"]', 'meta[name="twitter:image"]']) {
    assert.equal(await page.locator(selector).getAttribute("content"), image);
  }
  assert.equal(
    await page.locator('meta[name="twitter:card"]').getAttribute("content"),
    "summary_large_image",
  );
  await page.getByRole("heading", { name: "Initialize" }).waitFor();
  await page.locator('article p a[href$="/setup/"]').click();
  await page.getByRole("heading", { name: "Existing Projects" }).waitFor();
  await page.getByRole("link", { name: "configure_context()" }).click();
  await page.waitForURL(base + "api/#configure_context");
  await page.locator("h3#configure_context").waitFor();
  await page.locator("h3#post_deploy_status").waitFor({ state: "attached" });
  const event = await page.locator("h3#stepevent + .snippet pre").innerText();
  assert.match(event, /revision: str/);
  assert.doesNotMatch(event, /-> None/);
  assert.match(await page.locator("article").innerText(), /on_step_complete/);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
