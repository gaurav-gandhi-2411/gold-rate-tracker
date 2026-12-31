// tests/test_old_gold_headless.js -- the old-gold exchange calculator (flag old_gold) on the REAL page /tools/.
//
//   - flag off: no trace of it in the page;
//   - flag on: no default deduction: with none typed, only the value before any deduction, at the page's
//     own rate, and nothing to pay; the reader's rate and deduction give the rest; GST on the full price
//     of a new piece; a bad value is marked; a language
//     switch keeps what was typed; nothing typed leaves the page; no sideways scroll; every field labelled
//     and at least 44 px tall. 360, 390 and 1280 px.
//
// Run: node tests/test_old_gold_headless.js   (repo root; needs scraper/node_modules + Chromium)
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
    const src = fs.readFileSync(path.join(ROOT, "flags.js"), "utf8").replace("old_gold: true", "old_gold: false");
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

const num = (s) => Number(s.replace(/[^\d.]/g, ""));
const browser = await chromium.launch({
  headless: process.env.HEADED !== "1",
  executablePath: process.env.GRT_CHROME || undefined,
  args: LOCAL_ONLY_ARGS,
});
try {
  {
    const { ctx, page } = await open(browser, 390, { off: true });
    assert("flag off: no section, no field, no text", await page.evaluate(() =>
      !document.querySelector("[id^=oldgold-]") && !document.body.textContent.includes("old gold worth")));
    await page.goto(base, { waitUntil: "load" });
    assert("flag off: the home page has no button to it", await page.locator("#oldgold-link").isHidden() && await page.locator("#bill-link").isVisible());
    await ctx.close();
  }
  for (const width of [360, 390, 1280]) {
    console.log(`\n${width} px`);
    const { ctx, page, requests, errors } = await open(browser, width);
    const worth = () => page.evaluate(() => document.querySelector("[data-oldgold-worth]")?.dataset.oldgoldWorth ?? null);
    const full = () => page.evaluate(() => Number(document.querySelector("[data-oldgold-full]")?.dataset.oldgoldFull));
    const out = () => page.locator("#oldgold-results").innerText();
    await page.locator("#oldgold-section").scrollIntoViewIfNeeded();
    assert("it comes after the bill checker", await page.evaluate(() =>
      document.getElementById("bill-section").nextElementSibling?.id === "oldgold-section"));
    assert("empty form shows no result and marks nothing", (await worth()) === null
      && (await page.locator("#oldgold-section [aria-invalid=true]").count()) === 0);
    await page.waitForTimeout(600);
    const before = requests.length;
    await page.fill("#oldgold-grams", "10");
    const home = await ctx.newPage(); // the home page's own 22K figure
    await home.goto(base, { waitUntil: "load" });
    await home.waitForFunction(() => /\d/.test(document.getElementById("hero-price").textContent), null, { timeout: 20000 });
    const hero = num(await home.textContent("#hero-price"));
    await home.close();
    assert("the deduction starts empty, with a hint and no placeholder number", await page.evaluate(() => {
      const el = document.getElementById("oldgold-cut");
      return el.value === "" && !el.placeholder && /Type 0 if it takes off nothing/.test(document.getElementById(el.getAttribute("aria-describedby")).textContent);
    }));
    assert("a weight alone gives only the value before any deduction, at the home page's 22K rate",
      (await worth()) === null && (await full()) === hero * 10, `${hero} ${await full()}`);
    await page.fill("#oldgold-new", "200000");
    assert("with no deduction typed, nothing after it is shown, and the page says what is missing",
      (await worth()) === null && !/Left to pay|left over|GST|%/.test(await out())
      && /Type the shop's deduction/.test(await out()), await out());
    await page.fill("#oldgold-new", "");
    await page.fill("#oldgold-cut", "0");
    assert("a typed 0 is a deduction of nothing, not a missing one", (await worth()) === String(hero * 10));
    await page.fill("#oldgold-cut", "");
    const section = await page.locator("#oldgold-section").innerText();
    for (const [what, re] of [["the published figures are examples", /Two published examples, not a norm/],
      ["that the GST line is our reading", /our reading of the phone example/], ["what is left out", /Stones and any other fee/]]) {
      assert(`the page says ${what}`, re.test(section), section);
    }
    await page.selectOption("#oldgold-karat", "18");
    assert("another purity uses another rate", (await full()) < hero * 10);
    await page.selectOption("#oldgold-karat", "22");
    await page.fill("#oldgold-rate", "11700");
    await page.fill("#oldgold-cut", "4");
    assert("the reader's own rate and deduction are used", (await worth()) === "112320"
      && /Uses the rate you typed, ₹11,700/.test(await out()) && !/Type the shop's deduction/.test(await out()), await out());
    await page.fill("#oldgold-new", "200000");
    let text = await out();
    assert("GST is on the full price of the new piece", /6,000/.test(text) && /Left to pay\s+₹93,680/.test(text), text);
    await page.fill("#oldgold-new", "50000");
    text = await out();
    assert("old gold worth more than the new piece is said so, never a minus", /Old gold value left over\s+₹60,820/.test(text)
      && !/Left to pay/.test(text), text);
    await page.fill("#oldgold-new", "200000");
    if (process.env.SCREENSHOT_DIR) {
      await page.locator("#oldgold-section").screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `oldgold-${width}.png`), style: "header, .bottom-nav, nav { visibility: hidden !important; }" });
    }
    await page.fill("#oldgold-cut", "101");
    assert("a bad deduction is marked and gives no result", (await worth()) === null
      && (await page.getAttribute("#oldgold-cut", "aria-invalid")) === "true");
    await page.fill("#oldgold-cut", "4");
    await page.locator("#oldgold-rate").fill("");
    await page.locator("#oldgold-rate").focus();
    await page.keyboard.type("1e");
    assert("a half-typed rate is marked, not replaced by the page's", (await worth()) === null
      && (await page.getAttribute("#oldgold-rate", "aria-invalid")) === "true");
    await page.fill("#oldgold-rate", "11700");
    await page.selectOption("#lang-toggle", "hi");
    assert("a language switch keeps what was typed", (await page.inputValue("#oldgold-new")) === "200000"
      && (await worth()) === "112320");
    const hi = await page.locator("#oldgold-section").innerText();
    assert("the section is in Hindi", /सोने/.test(hi) && !/[A-Za-z]{4,}/.test(hi.replace(/Tanishq/g, "")), hi);
    if (process.env.SCREENSHOT_DIR) {
      await page.locator("#oldgold-section").screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `oldgold-hi-${width}.png`), style: "header, .bottom-nav, nav { visibility: hidden !important; }" });
    }
    assert("one section after the switch", (await page.locator("#oldgold-section").count()) === 1);
    assert("nothing typed is sent anywhere", !requests.slice(before).some((u) => /200000|11700|112320/.test(u)));
    const a11y = await page.evaluate(() => [...document.querySelectorAll("#oldgold-section input, #oldgold-section select")]
      .map((e) => ({ id: e.id, label: e.labels.length, h: e.getBoundingClientRect().height })));
    assert("every field has a label and is at least 44 px tall", a11y.length === 5 && a11y.every((f) => f.label === 1 && f.h >= 44), JSON.stringify(a11y));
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
