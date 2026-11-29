import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const sizes = [360, 390, 768, 1280];
const browser = await chromium.launch({ headless: true });
await mkdir("artifacts", { recursive: true });
try {
  for (const width of sizes) {
    const page = await browser.newPage({ viewport: { width, height: 900 }, deviceScaleFactor: 1 });
    await page.route("http://127.0.0.1:8000/**", route => route.abort());
    await page.goto("http://127.0.0.1:4319", { waitUntil: "domcontentloaded" });
    await page.waitForFunction(() => document.querySelector("#connection-label")?.textContent === "DISCONNECTED");
    assert.equal(await page.locator("#runtime-status").textContent(), "Backend disconnected");
    assert.equal(await page.locator("#runtime-indicator").evaluate(el => el.classList.contains("connected")), false);

    if (width <= 720) {
      await page.locator("#mobile-menu").click();
      assert.equal(await page.locator("#sidebar").evaluate(el => el.classList.contains("open")), true);
      await page.locator('[data-view="projects"]').click();
      assert.equal(await page.locator("#sidebar").evaluate(el => el.classList.contains("open")), false);
      await page.locator("#mobile-menu").click();
    }

    await page.locator("#new-project").click();
    assert.equal(await page.locator("#project-dialog").evaluate(el => el.open), true);
    const dialogWidth = await page.locator("#project-dialog").evaluate(el => el.getBoundingClientRect().width);
    assert.ok(dialogWidth <= width, `Project dialog overflow at ${width}px: ${dialogWidth}px`);
    await page.locator('[data-close="project-dialog"]').click();

    const dimensions = await page.evaluate(() => ({
      viewport: window.innerWidth,
      document: document.documentElement.scrollWidth,
      body: document.body.scrollWidth
    }));
    assert.ok(dimensions.document <= dimensions.viewport + 1, `Document horizontal overflow at ${width}px: ${JSON.stringify(dimensions)}`);
    assert.ok(dimensions.body <= dimensions.viewport + 1, `Body horizontal overflow at ${width}px: ${JSON.stringify(dimensions)}`);
    await page.screenshot({ path: `artifacts/orca-${width}.png`, fullPage: true });
    console.log(`PASS viewport ${width}px: no horizontal overflow; nav/dialog checks passed; disconnected state truthful`);
    await page.close();
  }
} finally {
  await browser.close();
}
