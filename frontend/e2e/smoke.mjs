// UI smoke test + screenshots. Usage: node e2e/smoke.mjs [baseUrl] [outDir]
// Needs a Chromium: `npx playwright install chromium` or set CHROME_PATH.
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const base = process.argv[2] ?? "http://localhost:5173";
const out = process.argv[3] ?? "./shots";
const fixture = fileURLToPath(new URL("./fixtures/portrait.jpg", import.meta.url));
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH, args: ["--no-sandbox"] });
const errors = [];
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (e) => errors.push(e.message));
const shot = (name) => page.screenshot({ path: `${out}/${name}.png` });

await page.goto(base, { waitUntil: "networkidle" });
await page.evaluate(() => sessionStorage.clear());
await page.reload({ waitUntil: "networkidle" });
await shot("01-home");
await page.setInputFiles("input[type=file]", fixture);
await page.waitForSelector("text=Image health", { timeout: 90_000 });
await shot("02-health-report");
await page.click("button:has-text('Refine')");
await page.waitForSelector("text=What changed", { timeout: 180_000 });
await shot("03-candidates");
await page.click("text=Keep and finish");
await page.waitForSelector("text=Your photo is ready", { timeout: 90_000 });
await shot("04-done");
await page.click("text=Share to Instagram");
await shot("05-publish");
await page.keyboard.press("Escape");

await page.goto(`${base}/coach`, { waitUntil: "networkidle" });
await page.fill("input[aria-label=PIN]", "246810");
const repeat = page.locator('input[aria-label="Repeat PIN"]');
if (await repeat.count()) await repeat.fill("246810");
await page.click("button[type=submit]");
await page.waitForSelector("text=Health screening", { timeout: 30_000 });
await shot("06-coach");
await page.goto(`${base}/advance`, { waitUntil: "networkidle" });
await shot("07-advance");

const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } });
await mobile.goto(base, { waitUntil: "networkidle" });
await mobile.screenshot({ path: `${out}/08-mobile.png` });
await browser.close();

if (errors.length) {
  console.error("Page errors:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`Smoke passed. Screenshots in ${out}`);
