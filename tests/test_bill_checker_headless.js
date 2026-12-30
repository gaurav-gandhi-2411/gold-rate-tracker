// tests/test_bill_checker_headless.js -- the bill checker (flag bill_checker, OFF) on the REAL page /tools/.
//
//   - flag off: no trace of it in the page;
//   - flag on (?ff= on 127.0.0.1 only): a correct bill adds up, a padded one shows the gap, a bad value
//     is marked, a language switch keeps what was typed, nothing typed leaves the page, no sideways
//     scroll, every field labelled and at least 44 px tall. 360, 390 and 1280 px.
//
// Run: node tests/test_bill_checker_headless.js   (repo root; needs scraper/node_modules + Chromium)
//      SCREENSHOT_DIR, HEADED=1, GRT_CHROME: as in tests/test_share_menu_headless.js.

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import { readServed } from "./helpers/site_data.js";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";
const { chromium } = pkg;

const ROOT = path.resolve(".");
const MIME = {
  ".html": "text/html", ".js": "application/javascript", ".css": "text/css",
  ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2",
};
const server = http.createServer((req, res) => {
  const u = req.url.split("?")[0];
  try {
    const file = path.join(ROOT, u.endsWith("/") ? `${u}index.html` : u);
    const data = readServed(file);
    res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream" });
    res.end(data);
  } catch {
    res.writeHead(404);
    res.end();
  }
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const base = `http://127.0.0.1:${server.address().port}/`;

let failures = 0;
function assert(label, cond, detail = "") {
  console.log(`  ${cond ? "PASS" : "FAIL"}  ${label}${cond || !detail ? "" : " -- " + detail}`);
  if (!cond) failures++;
}

async function open(browser, width, { off = false } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block" });
  const requests = [];
  await ctx.route("**/*", (r) => (r.request().url().startsWith(base) ? r.continue() : r.abort()));
  if (off) {
    const src = fs.readFileSync(path.join(ROOT, "flags.js"), "utf8").replace("bill_checker: true", "bill_checker: false");
    await ctx.route("**/flags.js*", (r) => r.fulfill({ contentType: "application/javascript", body: src }));
  }
  const page = await ctx.newPage();
  page.on("request", (r) => requests.push(r.url() + (r.postData() || "")));
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(`${base}tools/`, { waitUntil: "load" });
  await page.waitForFunction(() => allReadings.length && lastForecast, null, { timeout: 20000 });
  return { ctx, page, requests, errors };
}

// The choices of every select that do not fit their box (30 px is left for the arrow).
const clipped = (page) => page.evaluate(() => [...document.querySelectorAll("#bill-section select")].flatMap((s) => {
  const css = getComputedStyle(s);
  const c = document.createElement("canvas").getContext("2d");
  c.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
  const room = s.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight) - 30;
  return [...s.options].filter((o) => c.measureText(o.text).width > room).map((o) => `${o.text} (room ${Math.round(room)})`);
}));

const browser = await chromium.launch({
  headless: process.env.HEADED !== "1",
  executablePath: process.env.GRT_CHROME || undefined,
  args: LOCAL_ONLY_ARGS,
});
try {
  {
    const { ctx, page } = await open(browser, 390, { off: true });
    assert("flag off: no section, no field, no text", await page.evaluate(() =>
      !document.querySelector("#bill-section, [id^=bill-]") && !document.body.textContent.includes("Check a jeweller's bill")));
    await page.goto(base, { waitUntil: "load" });
    assert("flag off: the home page has no button to it", await page.locator("#bill-link").isHidden() && await page.locator("#oldgold-link").isVisible());
    await ctx.close();
  }
  for (const width of [360, 390, 1280]) {
    console.log(`\n${width} px`);
    const { ctx, page, requests, errors } = await open(browser, width);
    const sum = () => page.evaluate(() => document.querySelector("[data-bill-sum]")?.dataset.billSum ?? null);
    await page.locator("#bill-section").scrollIntoViewIfNeeded();
    assert("empty form asks for the numbers, shows no result and marks nothing", (await sum()) === null
      && (await page.locator("#bill-section [aria-invalid=true]").count()) === 0);
    assert("no choice is cut off", (await clipped(page)).length === 0, (await clipped(page)).join("; "));
    await page.waitForTimeout(600);
    const before = requests.length;
    await page.fill("#bill-grams", "10");
    await page.fill("#bill-rate", "11700");
    await page.fill("#bill-making", "10");
    await page.fill("#bill-total", "132561");
    assert("a correct bill adds up", (await sum()) === "ok");
    await page.fill("#bill-total", "135000");
    const text = await page.textContent("#bill-results");
    assert("a padded bill shows the gap", (await sum()) === "higher" && text.includes("2,439"), text);
    await page.fill("#bill-total", "132795");
    assert("5% GST on making is named as the extra", (await page.locator("[data-bill-job-rate]").count()) === 1);
    await page.fill("#bill-other", "1000");
    await page.fill("#bill-total", "133561");
    await page.selectOption("#bill-other-gst", "own");
    assert("hallmarking with its own GST is not taxed again", (await sum()) === "ok");
    const out = () => page.locator("#bill-results").innerText();
    assert("the row says GST is included", /GST included/.test(await out()));
    await page.fill("#bill-total", "140000");
    assert("a bill above its sum is called more", / more than its own/.test(await out()));
    await page.fill("#bill-total", "120000");
    assert("a bill below its sum is called less", / less than its own/.test(await out()));
    await page.fill("#bill-total", "133561");
    const rateLine = (await out()).match(/₹([\d,]+) per gram \(([\d.]+)%\) (above|below) .*₹([\d,]+) per gram/);
    const num = (s) => Number(s.replace(/,/g, ""));
    assert("the % is of this page's rate, and above/below is right", rateLine !== null
      && rateLine[2] === ((num(rateLine[1]) / num(rateLine[4])) * 100).toFixed(1)
      && rateLine[3] === (11700 > num(rateLine[4]) ? "above" : "below"), String(rateLine));
    await page.fill("#bill-rate", "20000"); // far off, where the two bases give different percentages
    const far = (await out()).match(/₹([\d,]+) per gram \(([\d.]+)%\) above .*₹([\d,]+) per gram/);
    assert("... far from it too", far !== null && far[2] === ((num(far[1]) / num(far[3])) * 100).toFixed(1), String(far));
    await page.fill("#bill-rate", "11700");
    await page.locator("#bill-stones").focus();
    await page.keyboard.type("1e");
    assert("a half-typed number is marked", (await page.locator("#bill-stones[aria-invalid=true]").count()) === 1);
    await page.fill("#bill-stones", "");
    await page.selectOption("#bill-other-gst", "with");
    assert("the choice changes the result", (await sum()) === "lower");
    await page.fill("#bill-other", "");
    await page.fill("#bill-total", "135000");
    assert("the rate is compared with this page's", /Gold rate: .*22K/.test(text), text);
    if (process.env.SCREENSHOT_DIR) {
      await page.locator("#bill-section").screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `bill-${width}.png`) });
    }
    await page.fill("#bill-grams", "0");
    assert("a bad value is marked and gives no result", (await sum()) === null
      && (await page.getAttribute("#bill-grams", "aria-invalid")) === "true");
    await page.fill("#bill-grams", "10");
    await page.selectOption("#lang-toggle", "hi");
    assert("a language switch keeps what was typed", (await page.inputValue("#bill-total")) === "135000" && (await sum()) === "higher");
    assert("no choice is cut off in Hindi", (await clipped(page)).length === 0, (await clipped(page)).join("; "));
    const hi = await page.locator("#bill-section").innerText();
    assert("the section is in Hindi", /बिल/.test(hi) && !/[A-Za-z]{4,}/.test(hi.replace(/Tanishq/g, "")), hi);
    if (process.env.SCREENSHOT_DIR) {
      await page.locator("#bill-section").screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `bill-hi-${width}.png`) });
    }
    assert("one section after the switch", (await page.locator("#bill-section").count()) === 1);
    assert("nothing typed is sent anywhere", !requests.slice(before).some((u) => /135000|132561|11700/.test(u)));
    const a11y = await page.evaluate(() => [...document.querySelectorAll("#bill-section input, #bill-section select")]
      .map((e) => ({ id: e.id, label: e.labels.length, h: e.getBoundingClientRect().height })));
    assert("every field has a label and is at least 44 px tall", a11y.length === 9 && a11y.every((f) => f.label === 1 && f.h >= 44), JSON.stringify(a11y));
    assert("no sideways scroll", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert("no page errors", errors.length === 0, errors.join("; "));
    await ctx.close();
  }
} finally {
  await browser.close();
  server.close();
}
console.log(failures ? `\n${failures} failed` : "\nall passed");
process.exit(failures ? 1 : 0);
