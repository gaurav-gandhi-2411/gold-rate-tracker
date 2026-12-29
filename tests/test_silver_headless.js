// tests/test_silver_headless.js -- the silver rate section (flag silver_rate) in the REAL page, headless Chromium.
//
// Covers: the rate, its change, date and units; that there is no chart and no older rate; weekend, old, loading, missing and malformed data;
// 360/390/1280 px in both languages; and that the rest of the page has exactly the same text, the same share
// message and the same data requests with the section on and off.
//
// Run: node tests/test_silver_headless.js   (from repo root; needs scraper/node_modules)
// SCREENSHOT_DIR=<dir> also writes silver-<width>.png and silver-hi-<width>.png.

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";
const { chromium } = pkg;

const ROOT = path.resolve(".");
const MIME = {
  ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
};
let failures = 0;
const check = (label, ok, detail = "") => {
  if (!ok) failures++;
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${label}${ok ? "" : ` -- ${detail}`}`);
};

const iso = (daysAgo) => new Date(Date.now() - daysAgo * 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const silver = (over = {}) => ({
  schema: 1, source: "IBJA", date: iso(0), fix: "pm", per_kg: 100126, change: { per_kg: 2926, since: iso(1), since_fix: "pm" }, ...over,
});

// `served` is what data/silver_rate.json answers: an object, a number (HTTP status) or a promise of one.
let served = silver();
let flagOn = true;
const server = http.createServer(async (req, res) => {
  let url = req.url.split("?")[0];
  if (url.endsWith("/")) url += "index.html";
  const send = (status, type, body) => { res.writeHead(status, { "Content-Type": type }); res.end(body); };
  if (url === "/data/silver_rate.json") {
    const s = await served;
    return typeof s === "number" ? send(s, "text/plain", "") : send(200, "application/json", JSON.stringify(s));
  }
  try {
    let body = fs.readFileSync(path.join(ROOT, url));
    if (url === "/flags.js" && !flagOn) body = String(body).replace("silver_rate: true,", "silver_rate: false,");
    return send(200, MIME[path.extname(url)] || "application/octet-stream", body);
  } catch { return send(404, "text/plain", "Not found"); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });

// Chart.js comes from a CDN on the live page. Here a small stand-in records what the page asks it to draw.
const CHART_STUB = `window.__charts = {}; window.Chart = class {
  constructor(el, cfg) { this.id = el.id; this.config = cfg; this.data = cfg.data; window.__charts[el.id] = this; }
  update() {} destroy() { delete window.__charts[this.id]; } static register() {}
};`;

async function open(route, width = 1280, { chart = true } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block", timezoneId: "Asia/Kolkata" });
  await ctx.addInitScript(() => { Math.random = () => 0.5; });
  if (chart) await ctx.addInitScript(CHART_STUB);
  const page = await ctx.newPage();
  const seen = { errors: [], data: [] };
  page.on("pageerror", (e) => seen.errors.push(e.message));
  page.on("request", (r) => { const m = r.url().match(/\/data\/[^?]+/); if (m) seen.data.push(m[0]); });
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  await page.goto(base + route, { waitUntil: "load" });
  await page.waitForFunction(() => /\d/.test(document.getElementById("hero-price").textContent), null, { timeout: 15000 });
  await page.waitForTimeout(700); // the number tick
  return { ctx, page, seen };
}
const text = (page) => page.locator("#silver-section").innerText();

try {
  for (const [lang, route] of [["en", "/"], ["hi", "/hi/"]]) {
    for (const width of [360, 390, 1280]) {
      console.log(`\n${lang} ${width} px`);
      served = silver();
      const { ctx, page, seen } = await open(route, width);
      const got = await text(page);
      check("rate per kg, per 10 g and per gram", ["1,00,126", "1,001.26", "100.13"].every((x) => got.includes(x)), got);
      check("the change, its share and the word for its direction", /↑/.test(got) && got.includes("2,926") && got.includes("3.0%"), got);
      check("it is counted since yesterday", got.includes(lang === "en" ? "since yesterday" : "बीते कल से"), got);
      check("no note on the day of the rate", (await page.locator("[data-silver-note]").count()) === 0);
      check("no advice wording", !/should (buy|sell)|buy now|sell now|good (time|price)|खरीद लें|बेच दें|अभी (खरीद|बेच)/i.test(got), got);
      check("no text left in the other language", lang === "en" ? !/[\u0900-\u097F]/.test(got) : !/\b(rate|per|Chart|silver)\b/i.test(got), got);
      const drawn = await page.evaluate(() => document.querySelectorAll("#silver-section canvas, #silver-section svg, #silver-section img, #silver-section table").length);
      check("no chart and no table of older rates", drawn === 0 && (got.match(/₹/g) || []).length === 4, `${drawn} ${got}`);
      const box = await page.evaluate(() => {
        const s = document.getElementById("silver-section");
        const cut = [...s.querySelectorAll("p, h2")].filter((el) => el.scrollWidth > el.clientWidth + 1).length;
        return { side: document.documentElement.scrollWidth <= window.innerWidth, cut };
      });
      check("no sideways scroll, nothing cut", box.side && box.cut === 0, JSON.stringify(box));
      check("no page errors", seen.errors.length === 0, seen.errors.join("; "));
      if (process.env.SCREENSHOT_DIR) {
        await page.locator("#silver-section").screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `silver-${lang === "hi" ? "hi-" : ""}${width}.png`) });
      }
      await ctx.close();
    }
  }

  console.log("\nOther states");
  const state = async (s) => {
    served = s;
    const o = await open("/");
    const out = { text: await text(o.page), hero: await o.page.textContent("#hero-price"), errors: o.seen.errors };
    await o.ctx.close();
    return out;
  };
  let s = await state(silver({ change: { per_kg: -2174, since: iso(1), since_fix: "am" }, fix: "am" }));
  check("a fall in the morning rate", /↓ ₹2,174 per kg \(2\.1%\)/.test(s.text) && /Morning rate of/.test(s.text), s.text);
  s = await state(silver({ change: { per_kg: 700, since: iso(0), since_fix: "am" } }));
  check("a change since the same day's morning is not shown", !/since|[↑↓]/.test(s.text) && /1,00,126/.test(s.text), s.text);
  s = await state(silver({ change: { per_kg: 700, since: iso(4), since_fix: "pm" } }));
  check("after a break the day is named by its date", /↑ ₹700 per kg \(0\.7%\) since \d{1,2} [A-Z]/.test(s.text) && !/yesterday/.test(s.text), s.text);
  s = await state(silver({ change: { per_kg: 0, since: iso(1), since_fix: "pm" } }));
  check("no change says so", /No change since/.test(s.text), s.text);
  s = await state(silver({ date: iso(2), change: null }));
  check("a rate of two days ago says it is the latest; no change is invented", /latest rate we have/.test(s.text) && !/[↑↓]/.test(s.text), s.text);
  s = await state(silver({ date: iso(9) }));
  check("a rate of nine days ago is called old", /9 days old/.test(s.text), s.text);
  for (const [name, bad] of [["HTTP 404", 404], ["an unknown shape", { schema: 2 }], ["a zero rate", silver({ per_kg: 0 })],
    ["a rate as text", silver({ per_kg: "<b>1</b>" })], ["a change without its fix", silver({ change: { per_kg: 5, since: iso(1) } })]]) {
    s = await state(bad);
    check(`${name}: says it can't show the rate, the gold price stands`, /can't show the silver rate/.test(s.text) && /\d/.test(s.hero) && !s.errors.length, JSON.stringify(s));
  }

  let release;
  served = new Promise((r) => { release = r; });
  const slow = await open("/");
  check("while loading: a placeholder, no number", (await slow.page.locator("#silver-body .calc-skeleton").count()) === 1 && !/₹\d/.test(await slow.page.locator("#silver-body").innerText()));
  release(silver());
  await slow.page.waitForSelector("[data-silver-per-kg='100126']");
  served = 500;
  await slow.page.click("#refresh-btn");
  await slow.page.waitForTimeout(700);
  check("a failed refresh keeps the last rate", (await slow.page.locator("[data-silver-per-kg='100126']").count()) === 1);
  await slow.page.selectOption("#lang-toggle", "hi");
  check("the language switch redraws it in Hindi", /चांदी/.test(await text(slow.page)));
  await slow.ctx.close();

  served = silver();
  const bare = await open("/", 1280, { chart: false });
  check("without the chart library the rate shows", /1,00,126/.test(await text(bare.page)));
  await bare.ctx.close();

  console.log("\nThe gold page is the same with silver on and off");
  const rest = async (route, on) => {
    flagOn = on;
    const { ctx, page, seen } = await open(route);
    await page.waitForLoadState("networkidle");
    const out = await page.evaluate(() => {
      const wa = document.getElementById("share-wa"); // the page fills in the message on the click
      wa.addEventListener("click", (e) => e.preventDefault());
      wa.click();
      const share = wa.href;
      const body = document.body.cloneNode(true);
      body.querySelector("#silver-section")?.remove();
      body.querySelectorAll("script").forEach((x) => x.remove());
      const gold = Object.entries(window.__charts).sort()
        .map(([id, c]) => [id, c.config.data.datasets.map((d) => d.data)]);
      return {
        html: body.innerHTML.replace(/ data-revealed="[^"]*"| style="[^"]*"/g, ""),
        gold: JSON.stringify(gold),
        title: document.title,
        share,
        silver: document.querySelectorAll("#silver-section").length,
      };
    });
    out.data = seen.data.filter((u) => u !== "/data/silver_rate.json").sort().join();
    await ctx.close();
    return out;
  };
  for (const route of ["/", "/hi/"]) {
    const on = await rest(route, true);
    const off = await rest(route, false);
    check(`${route}: the section is there only when on`, on.silver === 1 && off.silver === 0);
    for (const k of ["html", "gold", "title", "share", "data"]) {
      check(`${route}: same ${k} (${on[k].length} characters)`, on[k] === off[k] && on[k].length > 30, `${on[k].length} vs ${off[k].length}`);
    }
  }
} finally {
  await browser.close();
  server.close();
}
console.log(failures ? `\n${failures} check(s) failed` : "\nAll silver checks passed.");
process.exit(failures ? 1 : 0);
