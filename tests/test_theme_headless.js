// tests/test_theme_headless.js -- the light/dark switch in the REAL pages, headless Chromium.
//
// Covers: the page starts from the device setting, before the first paint; a choice is remembered on every page and
// survives a device change; blocked storage; the button's name in each language; the chart redraws; every visible
// text has WCAG AA contrast in both modes; and the header fits at 360 px in each language and freshness state.
//
// Run: node tests/test_theme_headless.js   (from repo root; needs scraper/node_modules)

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
const check = (label, ok, detail) => {
  if (!ok) failures++;
  console.log(`  ${ok ? "PASS" : "FAIL"}  ${label}${ok ? "" : ` -- ${JSON.stringify(detail)}`}`);
};

const server = http.createServer((req, res) => {
  let url = req.url.split("?")[0];
  if (url.endsWith("/")) url += "index.html";
  try {
    const body = fs.readFileSync(path.join(ROOT, url));
    res.writeHead(200, { "Content-Type": MIME[path.extname(url)] || "application/octet-stream" });
    res.end(body);
  } catch { res.writeHead(404); res.end(); }
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await pkg.chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });

// Chart.js comes from a CDN on the live page; this stand-in counts how often each chart is drawn.
const CHART_STUB = `window.__drawn = {}; window.Chart = class {
  constructor(el, cfg) { this.data = cfg.data; window.__drawn[el.id] = (window.__drawn[el.id] || []).concat(cfg.data.datasets[0].borderColor); }
  update() {} destroy() {} static register() {}
};`;
const BLOCKED = 'Object.defineProperty(window, "localStorage", { get() { throw new DOMException("blocked", "SecurityError"); } });';

async function open(width, colorScheme, init = "") {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block", timezoneId: "Asia/Kolkata", colorScheme });
  await ctx.addInitScript(CHART_STUB + init);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  return { ctx, page, errors };
}
const go = async (page, route) => {
  await page.goto(`${base}/${route}`, { waitUntil: "load" });
  await page.waitForTimeout(1500);
};
const theme = (page) => page.evaluate(() => document.documentElement.dataset.theme);
const name = (page) => page.getAttribute("#theme-toggle", "aria-label");

// Every visible text against the colour behind it. Text painted with a gradient (the big price) is skipped.
const contrast = () => {
  const px = (s) => { const m = (s.match(/[\d.]+/g) || [0, 0, 0, 0]).map(Number); return m.length < 4 ? [...m.slice(0, 3), 1] : m; };
  const over = (f, g) => [0, 1, 2].map((i) => f[i] * f[3] + g[i] * (1 - f[3]));
  const lum = (c) => {
    const [r, g, b] = c.map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const weak = {};
  let n = 0;
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const s = walk.currentNode.textContent.trim();
    const e = walk.currentNode.parentElement;
    if (!s || e.closest("script,style,option,noscript") || !e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) || !e.getClientRects().length) continue;
    const cs = getComputedStyle(e);
    if (cs.webkitTextFillColor === "rgba(0, 0, 0, 0)") continue;
    const layers = [];
    let opacity = 1;
    for (let x = e; x; x = x.parentElement) { layers.unshift(px(getComputedStyle(x).backgroundColor)); opacity *= +getComputedStyle(x).opacity; }
    let bg = [255, 255, 255];
    for (const l of layers) bg = over(l, bg);
    if (e.matches(".range-toggle button.active")) bg = px(getComputedStyle(e.parentElement, "::after").backgroundColor).slice(0, 3); // the sliding pill
    const f = px(cs.color);
    f[3] *= opacity;
    const [a, b] = [lum(over(f, bg)), lum(bg)];
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const size = parseFloat(cs.fontSize);
    n++;
    if (ratio < (size >= 24 || (size >= 18.66 && +cs.fontWeight >= 700) ? 3 : 4.5)) weak[`${e.tagName}.${e.className}`] = `${ratio.toFixed(2)} ${s.slice(0, 30)}`;
  }
  return { n, weak };
};

// The header with every text its freshness label can show: controls apart, nothing off screen, two lines at most.
const header = () => {
  const pill = document.getElementById("freshness-pill");
  const rels = [t("relMinAgo", { n: 35 }), t("relHoursAgo", { n: 12 }), t("relDaysAgo", { n: 5 })];
  const texts = [...rels, t("freshnessAwaiting"), t("freshnessAsOfClose", { weekday: weekdayLong(new Date("2026-12-24T06:00:00Z")) }),
    ...["freshnessEstimated", "freshnessConsensus", "freshnessNotUpdating", "freshnessStale"].flatMap((k) => rels.map((rel) => t(k, { rel })))];
  const bad = [];
  for (const s of texts) {
    pill.className = "freshness-pill freshness--stale";
    pill.textContent = s;
    const boxes = [...document.querySelectorAll(".app-header .app-title, .app-header .metal-switch, .app-header .freshness-pill, .app-header select, .app-header button")]
      .filter((e) => e.checkVisibility()).map((e) => e.getBoundingClientRect());
    const apart = boxes.every((a, i) => boxes.slice(i + 1).every((b) => a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1));
    const inside = boxes.every((b) => b.left >= 0 && b.right <= innerWidth) && document.documentElement.scrollWidth <= innerWidth;
    const range = document.createRange();
    range.selectNodeContents(pill);
    const lines = new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size;
    if (!apart || !inside || lines > 2) bad.push({ s, apart, inside, lines });
  }
  return { n: texts.length, bad };
};

for (const route of ["", "hi/", "ta/", "how-we-know.html", "tools/", "hi/tools/", "ta/tools/", "silver/", "hi/silver/", "ta/silver/"]) {
  for (const mode of ["light", "dark"]) {
    const { ctx, page, errors } = await open(360, mode);
    await go(page, route);
    const at = `/${route} ${mode}`;
    check(`${at}: starts from the device setting`, (await theme(page)) === mode, await theme(page));
    await page.evaluate(() => { for (const d of document.querySelectorAll("details")) d.open = true; });
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 600) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); }
      scrollTo(0, 0);
    });
    await page.waitForTimeout(700);
    const got = await page.evaluate(contrast);
    check(`${at}: AA contrast for all ${got.n} texts`, got.n > 20 && !Object.keys(got.weak).length, got);
    if (["", "hi/", "ta/"].includes(route) && mode === "light") {
      const h = await page.evaluate(header);
      check(`${at}: the header fits with all ${h.n} freshness texts`, h.n > 10 && !h.bad.length, h.bad);
    }
    check(`${at}: no page errors`, !errors.length, errors);
    await ctx.close();
  }
}

{
  const { ctx, page, errors } = await open(390, "light");
  await go(page, "");
  const before = await page.evaluate(() => JSON.parse(JSON.stringify(window.__drawn)));
  await page.focus("#theme-toggle");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(400);
  check("keyboard: Enter switches", (await theme(page)) === "dark" && (await name(page)) === "Switch to light mode", await name(page));
  const after = await page.evaluate(() => window.__drawn);
  check("both charts are drawn again, in the other mode's colour",
    Object.keys(before).length === 2 && Object.keys(before).every((k) => after[k].length > before[k].length && after[k].at(-1) !== before[k].at(-1)), { before, after });
  check("the browser's own bar follows", (await page.getAttribute('meta[name="theme-color"]', "content")) === "#1A1612");
  await page.selectOption("#lang-toggle", "hi");
  check("the button's name follows the language", (await name(page)) === "लाइट मोड चालू करें", await name(page));
  await page.emulateMedia({ colorScheme: "dark" });
  await page.emulateMedia({ colorScheme: "light" });
  check("a choice is not undone by the device", (await theme(page)) === "dark");
  // At "commit" nothing of the page's own scripts (all deferred) has run: only the script in <head> can have set it.
  for (const route of ["", "hi/", "ta/", "how-we-know.html"]) {
    await page.goto(`${base}/${route}`, { waitUntil: "commit" });
    await page.waitForFunction(() => document.body, null, { polling: 5 });
    check(`remembered on /${route}`, (await theme(page)) === "dark", await theme(page));
    await page.waitForLoadState("load");
  }
  for (const f of ["index.html", "how-we-know.html"]) {
    const html = fs.readFileSync(path.join(ROOT, f), "utf8");
    const at = html.indexOf('setAttribute("data-theme"');
    check(`${f}: the mode is set before the stylesheet`, at > 0 && at < html.indexOf('rel="stylesheet"'), at);
  }
  check("no page errors", !errors.length, errors);
  await ctx.close();
}

{
  const { ctx, page } = await open(390, "dark");
  await go(page, "");
  await page.emulateMedia({ colorScheme: "light" });
  await page.waitForTimeout(200);
  check("no choice made: follows the device while open", (await theme(page)) === "light");
  await ctx.close();
}

{
  const { ctx, page, errors } = await open(390, "light", BLOCKED);
  await go(page, "");
  await page.click("#theme-toggle");
  await page.emulateMedia({ colorScheme: "dark" });
  await page.emulateMedia({ colorScheme: "light" });
  check("blocked storage: the switch works for the visit", (await theme(page)) === "dark" && !errors.length, errors);
  await ctx.close();
}

await browser.close();
server.close();
console.log(failures ? `\n${failures} FAILED` : "\nAll theme checks passed");
process.exit(failures ? 1 : 0);
