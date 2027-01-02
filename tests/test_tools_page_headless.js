// tests/test_tools_page_headless.js -- the page /tools/ (bill checker and old-gold sum) and the ways to it, on the
// REAL pages in headless Chromium. The two calculators themselves: test_bill_checker_headless.js, test_old_gold_headless.js.
//
// Run: node tests/test_tools_page_headless.js   (from repo root; needs scraper/node_modules)

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import { readServed } from "./helpers/site_data.js";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";

const ROOT = path.resolve(".");
const MIME = { ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
let failures = 0;
const check = (label, ok, detail) => {
  if (!ok) failures++;
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${label}${ok ? "" : ` -- ${JSON.stringify(detail)}`}`);
};
const server = http.createServer((req, res) => {
  let url = req.url.split("?")[0];
  if (url.endsWith("/")) url += "index.html";
  try {
    const body = readServed(path.join(ROOT, url));
    res.writeHead(200, { "Content-Type": MIME[path.extname(url)] || "application/octet-stream" });
    res.end(body);
  } catch { res.writeHead(404); res.end(); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}/`;
const browser = await pkg.chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });

async function open(width, serviceWorkers = "block") {
  const ctx = await browser.newContext({ viewport: { width, height: 800 }, serviceWorkers, locale: "en-IN" });
  await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  return { ctx, page, errors };
}
const where = (page) => { const u = new URL(page.url()); return u.pathname + u.hash; };
// The section is what the reader sees first: under the sticky header, at the top.
const atTop = (page, id) => page.evaluate((i) => {
  const top = document.getElementById(i)?.getBoundingClientRect().top;
  const header = document.querySelector(".app-header").getBoundingClientRect().bottom;
  const end = scrollY + innerHeight >= document.documentElement.scrollHeight - 2; // a short page cannot scroll further
  return top >= header - 1 && (top < header + 40 || (end && top < innerHeight / 2));
}, id);

for (const lang of ["", "hi/"]) { // the forms arrive after the first paint: nothing already on the screen may move for them
  const { ctx, page } = await open(412);
  await page.addInitScript(() => {
    window.__shift = 0;
    new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.__shift += e.value))).observe({ type: "layout-shift", buffered: true });
  });
  await page.route(/\/tools\.js/, async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.fallback(); });
  await page.goto(`${base}${lang}tools/`, { waitUntil: "load" });
  await page.waitForSelector("#tools input");
  await page.waitForTimeout(500);
  const shift = await page.evaluate(() => window.__shift);
  check(`/${lang}tools/: the page keeps still while its forms arrive (${shift.toFixed(3)})`, shift < 0.02, shift);
  await ctx.close();
}

const NAME = { "": ["Check a jeweller's bill", "Today's gold rate"], "hi/": ["ज्वेलर का बिल", "सोने का भाव"] };
for (const lang of ["", "hi/"]) {
  const { ctx, page, errors } = await open(360);
  for (const [link, id] of [["bill-link", "bill-section"], ["oldgold-link", "oldgold-section"]]) {
    await page.goto(base + lang, { waitUntil: "load" });
    await page.waitForTimeout(700);
    check(`/${lang}: the home page no longer has ${id}`, (await page.locator(`#${id}`).count()) === 0);
    check(`/${lang}: "How much would you pay?" comes right before the two buttons`, await page.evaluate(() =>
      document.querySelector(".tool-links").previousElementSibling.id === "calculator-section"));
    const box = await page.locator(`#${link}`).boundingBox();
    check(`/${lang}: ${link} is at least 44 px tall`, box.height >= 44, box);
    await page.click(`#${link}`);
    await page.waitForURL(/tools/);
    await page.waitForTimeout(700);
    check(`/${lang}: ${link} opens /${lang}tools/ at the calculator`, where(page) === `/${lang}tools/#${id}` && await atTop(page, id), where(page));
    // links people saved before the move
    await page.goto(`${base}${lang}#${id}`, { waitUntil: "load" });
    await page.goto("about:blank");
    await page.goto(`${base}${lang}#${id}`, { waitUntil: "load" });
    await page.waitForURL(/tools/, { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(700);
    check(`/${lang}#${id}: the old link leads to the new page`, where(page) === `/${lang}tools/#${id}` && await atTop(page, id), where(page));
    await page.goBack();
    check(`/${lang}#${id}: Back leaves, and does not bounce`, page.url() === "about:blank", page.url());
    // the same link opened while the home page is already open, and one with a query string
    await page.goto(`${base}${lang}?utm_source=x`, { waitUntil: "load" });
    await page.waitForTimeout(500);
    await page.evaluate((h) => { location.hash = h; }, `#${id}`);
    await page.waitForURL(/tools/, { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(700);
    check(`/${lang}#${id}: also from the open home page, and the query string stays`, page.url() === `${base}${lang}tools/?utm_source=x#${id}`, page.url());
    check(`/${lang}tools/: a screen reader is told of a new result (${id})`, (await page.locator(`#${id} [aria-live="polite"]`).count()) === 1);
    await page.goBack();
    await page.waitForTimeout(700);
    check(`/${lang}#${id}: ... and Back returns to the home page, and stays there`, page.url() === `${base}${lang}?utm_source=x`, page.url());
    await page.goForward({ waitUntil: "load" });
  }
  const text = await page.innerText("main");
  check(`/${lang}tools/: in its language`, NAME[lang].every((s) => text.includes(s)), text.slice(0, 200));
  check(`/${lang}tools/: no sideways scroll`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.click(".back-link");
  await page.waitForLoadState("load");
  check(`/${lang}tools/: back to the home page in the same language`, where(page) === `/${lang}`, where(page));
  check(`/${lang}: no page errors`, !errors.length, errors);
  await ctx.close();
}

{
  const { ctx, page, errors } = await open(390);
  await page.goto(`${base}tools/`, { waitUntil: "load" });
  await page.waitForTimeout(500);
  await page.fill("#bill-grams", "8");
  await page.selectOption("#lang-toggle", "hi");
  check("Hindi switches in place and keeps what was typed", where(page) === "/tools/" && (await page.inputValue("#bill-grams")) === "8"
    && (await page.title()).includes("सोने का बिल"), await page.title());
  await page.goto(`${base}hi/tools/#oldgold-section`, { waitUntil: "load" });
  await page.waitForTimeout(500);
  await page.evaluate(() => { delete Navigator.prototype.share; });
  await page.click("#share-btn");
  await page.evaluate(() => document.getElementById("share-wa").addEventListener("click", (e) => e.preventDefault(), { capture: true }));
  await page.click("#share-wa");
  const shared = decodeURIComponent(await page.getAttribute("#share-wa", "href"));
  check("share sends this page's title and link", shared.includes(`${base}hi/tools/`) && shared.includes("सोने का बिल"), shared);
  check("no page errors", !errors.length, errors);
  await ctx.close();
}

{
  const { ctx, page, errors } = await open(390);
  await ctx.route(/\/data\//, (r) => r.fulfill({ status: 500, body: "" }));
  await page.goto(`${base}tools/`, { waitUntil: "load" });
  for (const [id, v] of [["bill-grams", "10"], ["bill-rate", "11700"], ["bill-making", "10"], ["bill-total", "132561"], ["oldgold-grams", "10"]]) await page.fill(`#${id}`, v);
  const bill = await page.innerText("#bill-results");
  check("our rate did not load: the bill is still checked, and the page says there is no rate to compare with",
    /adds up/.test(bill) && /no 22K rate to compare/.test(bill), bill);
  check("... and the old-gold sum asks for the shop's rate", /Type the shop's rate/.test(await page.innerText("#oldgold-results")));
  check("... with no page errors", !errors.length, errors);
  await ctx.close();
}

{
  const { ctx, page } = await open(390, "allow");
  await page.goto(base, { waitUntil: "load" });
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.waitForFunction(async () => (await caches.keys()).length > 0 && (await (await caches.open((await caches.keys())[0])).keys()).length > 25, null, { timeout: 20000 });
  await page.waitForTimeout(3500); // the first visit stores the price data 2 s after the worker takes over
  await ctx.setOffline(true);
  for (const route of ["tools/", "hi/tools/"]) {
    await page.goto(base + route, { waitUntil: "load" });
    await page.waitForTimeout(700);
    await page.fill("#oldgold-grams", "10");
    check(`offline /${route} opens and works, never visited before`, (await page.locator("[data-oldgold-full]").count()) === 1
      && (await page.evaluate(() => document.documentElement.dataset.page)) === "tools");
  }
  await ctx.close();
}

await browser.close();
server.close();
console.log(failures ? `\n${failures} FAILED` : "\nAll tools page checks passed");
process.exit(failures ? 1 : 0);
