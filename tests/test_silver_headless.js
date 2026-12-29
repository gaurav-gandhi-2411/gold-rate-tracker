// tests/test_silver_headless.js -- the silver page (/silver/) and the header's Gold | Silver switch, headless Chromium.
//
// Covers: the rate, its change, date, units and freshness note; the chart (rows, range, gap, colours, the takedown
// flag, a bad file, no chart library); the cost sum; the share message; loading, missing and malformed data; the
// switch and the language list; 360/390/1280 px in three languages; and that the gold page carries no silver
// data and keeps its own colours.
//
// Run: node tests/test_silver_headless.js   (from repo root; needs scraper/node_modules)

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";

const ROOT = path.resolve(".");
const MIME = {
  ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
};
let failures = 0;
const check = (label, ok, detail = "") => {
  if (!ok) failures++;
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${label}${ok ? "" : ` -- ${typeof detail === "string" ? detail : JSON.stringify(detail)}`}`);
};

const iso = (daysAgo) => new Date(Date.now() - daysAgo * 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const rate = (over = {}) => ({
  schema: 1, source: "IBJA", date: iso(0), fix: "pm", per_kg: 100126, change: { per_kg: 2926, since: iso(1), since_fix: "pm" }, ...over,
});
// Invented rates of the last 90 days: weekdays only, and a break of 11 days about 50 days ago.
const history = (over = {}) => {
  const rows = [];
  for (let i = 90; i >= 0; i--) {
    if ([0, 6].includes(new Date(iso(i)).getUTCDay()) || (i >= 45 && i <= 55)) continue;
    rows.push([iso(i), 100000 + ((i * 37) % 900)]);
  }
  return { schema: 1, source: "IBJA", fix: "pm", unit: "INR per kg", rows, ...over };
};

// What each data file answers: an object, a number (HTTP status) or a promise of one. Flags to switch off.
let served = {};
let off = [];
let forecastOn = false;
const reset = () => { served = { "/data/silver_rate.json": rate(), "/data/silver_history.json": history() }; off = []; };
reset();
const server = http.createServer(async (req, res) => {
  let url = req.url.split("?")[0];
  if (url.endsWith("/")) url += "index.html";
  const send = (status, type, body) => { res.writeHead(status, { "Content-Type": type }); res.end(body); };
  if (url in served) {
    const s = await served[url];
    return typeof s === "number" ? send(s, "text/plain", "") : send(200, "application/json", JSON.stringify(s));
  }
  try {
    let body = fs.readFileSync(path.join(ROOT, url));
    if (url === "/flags.js") {
      for (const f of off) body = String(body).replace(`${f}: true,`, `${f}: false,`);
      body = String(body).replace(/silver_forecast: (true|false),/, `silver_forecast: ${forecastOn},`);
    }
    return send(200, MIME[path.extname(url)] || "application/octet-stream", body);
  } catch { return send(404, "text/plain", "Not found"); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await pkg.chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });

// Chart.js comes from a CDN on the live page. Here a small stand-in records what the page asks it to draw.
const CHART_STUB = `window.__charts = {}; window.Chart = class {
  constructor(el, cfg) { this.id = el.id; this.config = cfg; this.data = cfg.data; window.__charts[el.id] = this; }
  update() {} destroy() { delete window.__charts[this.id]; } static register() {}
};`;

async function open(route, width = 1280, { chart = true } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block", timezoneId: "Asia/Kolkata", colorScheme: "dark" });
  if (chart) await ctx.addInitScript(CHART_STUB);
  const page = await ctx.newPage();
  const seen = { errors: [], data: [] };
  page.on("pageerror", (e) => seen.errors.push(e.message));
  page.on("request", (r) => { const m = r.url().match(/\/data\/[^?]+/); if (m) seen.data.push(m[0]); });
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  await page.goto(base + route, { waitUntil: "load" });
  await page.waitForTimeout(700);
  return { ctx, page, seen };
}
const text = (page) => page.locator("main").innerText();
const drawn = (page) => page.evaluate(() => {
  const c = window.__charts["silver-chart"];
  if (!c) return null;
  const s = c.config.data.datasets[0];
  const tip = c.config.options.plugins.tooltip.callbacks;
  return {
    data: s.data, join: s.spanGaps, tension: s.tension, color: s.borderColor, tick: c.config.options.scales.x.ticks.callback(s.data[0].x),
    n: c.config.data.datasets.length, title: tip.title([{ dataIndex: 0 }]), label: tip.label({ parsed: { y: 100126 } }),
  };
});

const OTHER = { en: /[\u0900-\u097F\u0B80-\u0BFF]/, hi: /[\u0B80-\u0BFF]|\b(rate|silver|chart|gram|per)\b/i, ta: /[\u0900-\u097F]|\b(rate|silver|chart|gram|per)\b/i };

try {
  for (const [lang, route] of [["en", "/silver/"], ["hi", "/hi/silver/"], ["ta", "/ta/silver/"]]) {
    for (const width of [360, 390, 1280]) {
      console.log(`\n${lang} ${width} px`);
      const { ctx, page, seen } = await open(route, width);
      const got = await text(page);
      check("rate per kg, per 10 g and per gram", ["1,00,126", "1,001.26", "100.13"].every((x) => got.includes(x)), got);
      check("the change, its share and direction", /↑/.test(got) && got.includes("2,926") && got.includes("3.0%"), got);
      check("the note calls it today's rate", (await page.getAttribute("[data-silver-note]", "data-silver-note")) === "today");
      check("no advice and no forecast wording", !/should (buy|sell)|buy now|sell now|good (time|price)|will (rise|fall)|expected|खरीद लें|बेच दें|बढ़ेगा|गिरेगा/i.test(got), got);
      check("no text in another language", !OTHER[lang].test(got), got.match(OTHER[lang])?.[0]);
      const box = await page.evaluate(() => {
        const cut = [...document.querySelectorAll("main p, main h1, main h2, main li, main label, .metal-switch a")]
          .filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent.slice(0, 30));
        const nav = document.querySelector(".metal-switch");
        return { side: document.documentElement.scrollWidth <= innerWidth, cut, current: nav.querySelector("[aria-current]").dataset.metal, tall: Math.min(...[...nav.querySelectorAll("a")].map((a) => { // the height a tap reaches, through whatever lies on top
          const r = a.getBoundingClientRect();
          let n = 0;
          for (let y = r.top - 20; y < r.bottom + 20; y++) if (document.elementFromPoint(r.left + r.width / 2, y) === a) n++;
          return n;
        })) };
      });
      check("no sideways scroll, nothing cut", box.side && !box.cut.length, box);
      check("the switch marks silver, and a tap reaches its links over at least 40 px", box.current === "silver" && box.tall >= 40, box);
      check("no page errors", !seen.errors.length, seen.errors);
      check("only the silver files are fetched", seen.data.sort().join() === "/data/silver_history.json,/data/silver_rate.json", seen.data);
      await ctx.close();
    }
  }

  console.log("\nChart");
  let o = await open("/silver/");
  let c = await drawn(o.page);
  const all = history().rows;
  const newest = all.at(-1);
  const days = (n) => all.filter((r) => Date.parse(r[0]) >= Date.parse(newest[0]) - n * 86_400_000).length;
  check("straight lines between rates, no invented curve", c.tension === 0, c.tension);
  check("one series, 30 days at first", c.n === 1 && c.data.length === days(30), c.data.length);
  check("a point stands at 17:00 IST of its day", c.data.at(-1).x === Date.parse(`${newest[0]}T17:00:00+05:30`) && c.data.at(-1).y === newest[1]);
  check("the tooltip has the year and the unit", /\d{4}/.test(c.title) && c.label === "₹1,00,126 per kg", c);
  await o.page.click('[data-range="7"]');
  check("7 days", (await drawn(o.page)).data.length === days(7));
  await o.page.click('[data-range="all"]');
  c = await drawn(o.page);
  check("all of them", c.data.length === all.length, c.data.length);
  const gaps = c.data.slice(1).map((p, i) => p.x - c.data[i].x).filter((g) => g > c.join);
  check("the 11-day break is not joined, weekends are", gaps.length === 1 && c.join === 7 * 86_400_000, { gaps, join: c.join });
  const chosen = await o.page.evaluate(() => [...document.querySelectorAll('.range-toggle [aria-selected="true"]')].map((b) => b.dataset.range).join());
  check("the buttons say which range is on", chosen === "all", chosen);
  const first = await o.page.evaluate((d) => fmtDateShort(d, true), all[0][0]);
  const note = await o.page.textContent("#silver-chart-note");
  check("the note names the source and the first day", /IBJA's afternoon rate/.test(note) && note.includes(first), note);
  const dark = c.color;
  await o.page.click("#theme-toggle");
  c = await drawn(o.page);
  check("a theme change redraws it in the other mode's silver", c.color !== dark && /^#/.test(c.color), [dark, c.color]);
  const bar = await o.page.getAttribute('meta[name="theme-color"]', "content");
  check("the browser's bar follows the silver background", bar.toUpperCase() === "#F3F5F8", bar);
  await o.page.selectOption("#lang-toggle", "hi");
  check("the language switch redraws page and chart in Hindi", /चांदी/.test(await text(o.page)) && /किलो/.test((await drawn(o.page)).label));
  await o.ctx.close();

  served["/data/silver_history.json"] = history({ rows: [["2025-12-29", 100000], ["2025-12-30", 100400], ["2026-01-02", 100900]] });
  o = await open("/silver/");
  await o.page.click('[data-range="all"]');
  c = await drawn(o.page);
  check("across a new year the axis carries the year", /2025/.test(c.tick), c.tick);
  await o.ctx.close();

  const chartState = async (value, opts) => {
    served["/data/silver_history.json"] = value;
    const x = await open("/silver/", 1280, opts);
    const out = {
      shown: await x.page.locator("#silver-chart-section").isVisible(), canvas: await x.page.locator("#silver-chart").isVisible(),
      note: await x.page.textContent("#silver-chart-note"), drawn: opts?.chart === false ? null : await drawn(x.page), rate: (await text(x.page)).includes("1,00,126"),
      asked: x.seen.data.includes("/data/silver_history.json"), errors: x.seen.errors,
    };
    await x.ctx.close();
    return out;
  };
  const bad = history();
  bad.rows[5] = [bad.rows[5][0], bad.rows[5][1] * 10];
  for (const [name, v] of [["HTTP 404", 404], ["a taken-down file", history({ rows: [] })], ["one wrong row", bad]]) {
    const s = await chartState(v);
    check(`${name}: no chart, says so, the rate stands`, !s.canvas && !s.drawn && /can't show the chart/.test(s.note) && s.rate && !s.errors.length, s);
  }
  let s = await chartState(history(), { chart: false });
  check("without the chart library: no empty box, the rate stands", !s.canvas && s.rate && !s.errors.length, s);
  off = ["silver_history"];
  s = await chartState(history());
  check("takedown flag off: no section, no request, the rate stands", !s.shown && !s.asked && s.rate && !s.errors.length, s);
  reset();

  console.log("\nThe forecast");
  const forecast = (over = {}) => ({
    schema: 1, record: { days: 20, miss_pct: 1.02, no_change_miss_pct: 1.7, held_pct: 81 },
    forecast: { base: { date: iso(0), fix: "pm", per_kg: 100126 }, target: { date: iso(-1), fix: "am" }, until: new Date(Date.now() + 86_400_000).toISOString(), low: 98123, per_kg: 100543, high: 103021 }, ...over,
  });
  const nextState = async (route, width, v) => {
    if (v !== undefined) served["/data/silver_forecast.json"] = v;
    const x = await open(route, width);
    const out = {
      shown: await x.page.locator("#silver-next-section").isVisible(), text: await text(x.page), asked: x.seen.data.includes("/data/silver_forecast.json"),
      scope: await x.page.textContent("#silver-scope"), errors: x.seen.errors, side: await x.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    };
    await x.ctx.close();
    return out;
  };
  s = await nextState("/silver/", 390, forecast());
  check("off: no forecast, no request, one line says it is being tested", !s.shown && !s.asked && /testing a silver forecast/.test(s.scope) && !s.text.includes("1,00,543"), s);
  forecastOn = true;
  for (const route of ["/silver/", "/hi/silver/", "/ta/silver/"]) {
    s = await nextState(route, 360);
    check(`on, ${route}: the estimate, its range and its measured record`, s.shown && ["1,00,543", "98,123", "1,03,021", "20", "1.02%", "1.7%", "81%", "80%"].every((x) => s.text.includes(x)) && s.side && !s.errors.length, s);
    check(`on, ${route}: the line about testing goes away, and no other language appears`, !/testing|परख रहे|சோதித்து/.test(s.scope) && !OTHER[route === "/silver/" ? "en" : route.slice(1, 3)].test(s.text), s.scope);
  }
  for (const [name, v] of [["HTTP 404", 404], ["taken off the page", forecast({ forecast: null })],
    ["made from another rate", forecast({ forecast: { ...forecast().forecast, base: { date: iso(1), fix: "pm", per_kg: 100126 } } })], ["an unknown shape", { schema: 2 }]]) {
    s = await nextState("/silver/", 390, v);
    check(`on, ${name}: no forecast, the rate stands, the testing line is back`, !s.shown && s.text.includes("1,00,126") && /testing a silver forecast/.test(s.scope) && !s.errors.length, s);
  }
  forecastOn = false;
  reset();

  console.log("\nCost");
  o = await open("/silver/", 390);
  const cost = async (v) => { await o.page.fill("#silver-grams", v); return o.page.locator("#silver-cost").innerText(); };
  const wrong = () => o.page.getAttribute("#silver-grams", "aria-invalid");
  let said = await cost("50");
  check("50 g: metal, 3% GST and total", ["5,006.30", "150.19", "5,156.49"].every((x) => said.includes(x)) && /GST \(3%\)/.test(said), said);
  said = await cost("1000");
  check("a kilo: whole rupees", said.includes("1,00,126") && said.includes("1,03,130") && !/\.\d\d/.test(said), said);
  said = await cost("0");
  check("zero: no sum, marked wrong", !/₹/.test(said) && (await wrong()) === "true", said);
  said = await cost("1000001");
  check("more than 1,000 kg: no sum, marked wrong", !/₹/.test(said) && (await wrong()) === "true", said);
  said = await cost("");
  check("empty: asks for a quantity, not marked wrong", /Enter a quantity/.test(said) && (await wrong()) === "false", said);

  console.log("\nShare");
  const href = await o.page.evaluate(() => {
    const a = document.getElementById("share-wa"); // the page fills in the message on the click
    a.addEventListener("click", (e) => e.preventDefault());
    a.click();
    return decodeURIComponent(a.href);
  });
  check("the message is about silver, with its unit, and links here", /Silver rate: ₹1,00,126 per kg/.test(href) && href.endsWith("/silver/") && !/gold rate/i.test(href.split("\n")[0]), href);
  await o.ctx.close();

  console.log("\nOther states of the rate");
  const state = async (v) => {
    served["/data/silver_rate.json"] = v;
    const x = await open("/silver/");
    const out = {
      text: await x.page.locator("#silver-body").innerText(), errors: x.seen.errors,
      note: await x.page.evaluate(() => document.querySelector("[data-silver-note]")?.dataset.silverNote ?? null),
    };
    await x.ctx.close();
    return out;
  };
  s = await state(rate({ change: { per_kg: -2174, since: iso(1), since_fix: "am" }, fix: "am" }));
  check("a fall in the morning rate", /↓ ₹2,174 per kg \(2\.1%\)/.test(s.text) && /Morning rate of/.test(s.text), s.text);
  s = await state(rate({ change: { per_kg: 700, since: iso(0), since_fix: "am" } }));
  check("a change since the same day's morning is not shown", !/since|[↑↓]/.test(s.text) && /1,00,126/.test(s.text), s.text);
  s = await state(rate({ change: { per_kg: 700, since: iso(4), since_fix: "pm" } }));
  check("after a break the day is named by its date", /since \d{1,2} [A-Z]/.test(s.text) && !/yesterday/.test(s.text), s.text);
  s = await state(rate({ date: iso(2), change: null }));
  check("two days old: the latest rate; no change is invented", s.note === "latest" && !/[↑↓]/.test(s.text), s);
  s = await state(rate({ date: iso(9) }));
  check("nine days old: called old", s.note === "old" && /9 days old/.test(s.text), s);
  for (const [name, v] of [["HTTP 404", 404], ["an unknown shape", { schema: 2 }], ["a zero rate", rate({ per_kg: 0 })],
    ["a rate as text", rate({ per_kg: "<b>1</b>" })], ["a change without its fix", rate({ change: { per_kg: 5, since: iso(1) } })]]) {
    s = await state(v);
    check(`${name}: says it can't show the rate`, /can't show the silver rate/.test(s.text) && !s.errors.length, s);
  }
  reset();
  let release;
  served["/data/silver_rate.json"] = new Promise((r) => { release = r; });
  o = await open("/silver/");
  const body = o.page.locator("#silver-body");
  check("while loading: a placeholder, no number", (await body.locator(".calc-skeleton").count()) === 1 && !/₹\d/.test(await body.innerText()));
  release(rate());
  await o.page.waitForSelector("[data-silver-per-kg='100126']");
  served["/data/silver_rate.json"] = 500;
  served["/data/silver_history.json"] = 500;
  await o.page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await o.page.waitForTimeout(500);
  check("a failed refresh keeps the last rate and chart", (await o.page.locator("[data-silver-per-kg='100126']").count()) === 1 && (await drawn(o.page)) !== null);
  await o.ctx.close();
  reset();

  console.log("\nThe switch, the language list and the gold page");
  o = await open("/", 360);
  for (const mode of ["dark", "light"]) {
    if (mode === "light") await o.page.click("#theme-toggle");
    await o.page.waitForTimeout(400);
    const sw = await o.page.evaluate(() => {
      const lum = (s) => { const [r, g, b] = s.match(/[\d.]+/g).slice(0, 3).map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
      const nav = document.querySelector(".metal-switch");
      const [a, b] = [lum(getComputedStyle(nav).borderTopColor), lum(getComputedStyle(document.body).backgroundColor)];
      const pill = document.getElementById("freshness-pill");
      const tall = ["5 min ago", "Not updating · 12 hours ago, two lines"].map((s) => { // a long label moves the switch up
        pill.textContent = s;
        const link = nav.querySelector('[data-metal="silver"]');
        const r = link.getBoundingClientRect();
        let n = 0;
        for (let y = 0; y < 80; y++) if (document.elementFromPoint(r.left + r.width / 2, y) === link) n++;
        return n;
      });
      return { border: (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), tall };
    });
    check(`gold page, 360 px, ${mode}: the switch has a 3:1 border and 40 px on the screen to tap, whatever the label under it says`, sw.border >= 3 && sw.tall.every((n) => n >= 40), sw);
  }
  await o.ctx.close();
  o = await open("/hi/");
  const gold = await o.page.evaluate(() => ({
    silver: document.querySelectorAll("#silver-section, #silver-body").length, ink: getComputedStyle(document.documentElement).getPropertyValue("--ink").trim(),
    current: document.querySelector(".metal-switch [aria-current]").dataset.metal,
  }));
  check("the gold page has no silver section, asks for no silver file and keeps its own background",
    gold.silver === 0 && gold.current === "gold" && gold.ink === "#1A1612" && !o.seen.data.some((u) => /silver/.test(u)), { gold, data: o.seen.data });
  const lands = async (label, pathname) => {
    const ok = await o.page.waitForURL((u) => u.pathname === pathname, { timeout: 5000 }).then(() => true, () => false);
    check(label, ok, o.page.url());
  };
  await o.page.click('[data-metal="silver"]');
  await lands("Silver on the Hindi gold page opens the Hindi silver page", "/hi/silver/");
  await o.page.selectOption("#lang-toggle", "ta");
  await lands("Tamil from the language list stays on silver", "/ta/silver/");
  await o.page.click('[data-metal="gold"]');
  await lands("Gold goes back in Tamil", "/ta/");
  await o.ctx.close();
  o = await open("/#silver-section");
  await lands("an old link to the silver section opens the silver page", "/silver/");
  await o.ctx.close();
  off = ["silver_rate"];
  o = await open("/silver/");
  const dead = { switch: await o.page.locator(".metal-switch").isVisible(), chart: await o.page.locator("#silver-chart-section").isVisible(), text: await text(o.page), data: o.seen.data };
  check("flag silver_rate off: no switch, no request, no rate and no chart", !dead.switch && !dead.chart && !dead.data.length && /can't show the silver rate/.test(dead.text), dead);
  await o.ctx.close();

  console.log("\nOffline");
  reset();
  {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 900 }, serviceWorkers: "allow", timezoneId: "Asia/Kolkata" });
    const page = await ctx.newPage();
    await ctx.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
    await page.goto(`${base}/`, { waitUntil: "load" }); // only the gold page has been seen
    await page.evaluate(() => navigator.serviceWorker.ready);
    await page.waitForFunction(async () => (await caches.keys()).length > 0 && (await (await caches.open((await caches.keys())[0])).keys()).length > 25, null, { timeout: 20000 });
    await page.waitForTimeout(3500); // the first visit stores the data files 2 s after the worker takes over
    await ctx.setOffline(true);
    for (const route of ["/silver/", "/hi/silver/", "/ta/silver/"]) {
      await page.goto(base + route, { waitUntil: "load" });
      await page.waitForTimeout(700);
      const got = await page.evaluate(() => [document.documentElement.dataset.page, document.querySelector("[data-silver-per-kg]")?.dataset.silverPerKg, silverHistory && silverHistory.length > 20]);
      check(`offline ${route} opens with the last rate and its history, after a visit to the gold page only`, got.join() === "silver,100126,true", got);
    }
    await ctx.close();
  }
} finally {
  await browser.close();
  server.close();
}
console.log(failures ? `\n${failures} check(s) failed` : "\nAll silver page checks passed.");
process.exit(failures ? 1 : 0);
