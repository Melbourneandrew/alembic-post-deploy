// Run pnpm generate:preview from docs/ with Chrome installed.
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

async function inline(path) {
  return (await readFile(new URL(path, import.meta.url))).toString("base64");
}

const font = await inline(
  "../node_modules/@fontsource-variable/ibm-plex-sans/files/ibm-plex-sans-latin-wght-normal.woff2",
);
const terrain = await inline("./terrain.png");
const browser = await chromium.launch({ channel: "chrome" });
try {
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  await page.setContent(`
    <style>
      @font-face {
        font-family: Plex;
        src: url(data:font/woff2;base64,${font});
        font-weight: 100 700;
      }
      body {
        margin: 0;
        padding-top: 104px;
        background: #111116 url(data:image/png;base64,${terrain}) center top / 1200px 630px no-repeat;
        background-blend-mode: screen;
        text-align: center;
        font-family: Plex, sans-serif;
      }
      h1 { margin: 0; color: #f2f2f5; font: 650 104px/1.2 Plex; letter-spacing: -0.055em; }
      p { margin: 14px 0 0; color: #c5b4ff; font-size: 45px; letter-spacing: -0.022em; }
    </style>
    <h1>alembic-post-deploy</h1>
    <p>Two-phase migrations for Alembic</p>
  `);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "public/social.png" });
} finally {
  await browser.close();
}
