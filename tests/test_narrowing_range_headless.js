// tests/test_narrowing_range_headless.js -- the narrowing-range card (flag narrowing_range, OFF) in the
// REAL page: real index.html / app.js / style.css / flags.js in headless Chromium, with the flag turned
// on the same way tests/test_page_v2_headless.js does it (?ff= on 127.0.0.1). data/forecast.json is
// served as the committed file PLUS a `narrowing` block from tests/fixtures/forecast_narrowing.json
// (nothing in the repo produces that block yet); no file under data/ is touched.
//
// Covers: card absent when the flag is off / the block is absent, malformed or stale; the data state
// (range text, one row per slot, current marked, bars at different positions, local-time labels with
// zone); aria-live on the range line only; loading / empty / error states; Retry re-fetches; the live
// region survives a language switch; and 360 px (EN and HI) with five-digit prices: no sideways scroll,
// nothing clipped, Hindi note text at least 14 px.
//
// Run: node tests/test_narrowing_range_headless.js  (from repo root)
// Requires: scraper/node_modules (npm ci in scraper/ first)

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import { readServed, readSiteJson } from "./helpers/site_data.js";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";
import { narrowingBlock } from "./helpers/narrowing_fixture.js";
const { chromium } = pkg;

const MIME = {
  ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
};

function startServer(root) {
  const server = http.createServer((req, res) => {
    const urlPath = req.url.split("?")[0];
    const filePath = path.join(root, urlPath === "/" ? "index.html" : urlPath);
    try {
      let data = readServed(filePath);
      // The cases below start from the flag OFF, also once an ADR 082 band has switched it on for real.
      if (path.basename(filePath) === "flags.js") data = String(data).replace("narrowing_range: true,", "narrowing_range: false,");
      res.writeHead(200, { "Content-Type": MIME[path.extname(filePath)] || "application/octet-stream" });
      res.end(data);
    } catch {
      res.writeHead(404);
      res.end("Not found");
    }
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port }));
  });
}

const ROOT = path.resolve(".");
const PASS = "\x1b[32mPASS\x1b[0m";
const FAIL = "\x1b[31mFAIL\x1b[0m";
let failures = 0;
function assert(label, condition, detail = "") {
  if (condition) console.log(`  ${PASS}  ${label}`);
  else { console.log(`  ${FAIL}  ${label}${detail ? " -- " + detail : ""}`); failures++; }
}

const REAL_FORECAST = readSiteJson("forecast.json");
const forecastWith = (narrowing) => ({ ...REAL_FORECAST, ...(narrowing === undefined ? {} : { narrowing }) });

// A page whose forecast.json comes from `getBody()` (called per request; returns {status, body}).
async function openPage(browser, base, { width = 1280, lang = "en", timezoneId = "Asia/Kolkata", ff = "narrowing_range", getBody }) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: "block", timezoneId });
  await ctx.addInitScript((l) => { try { localStorage.setItem("lang", l); } catch { /* default language */ } }, lang);
  const page = await ctx.newPage();
  const counter = { forecastRequests: 0 };
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  await page.route("**/data/forecast.json*", async (route) => {
    counter.forecastRequests++;
    const { status = 200, body, delay } = await getBody();
    if (delay) await delay;
    await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body ?? {}) });
  });
  await page.goto(`${base}/${ff ? `?ff=${ff}` : ""}`, { waitUntil: "load" });
  await page.waitForFunction(() => {
    const p = document.getElementById("hero-price");
    return p && p.textContent.trim() !== "" && p.textContent.trim() !== "—";
  }, null, { timeout: 15000 });
  return { ctx, page, counter };
}

const cardState = (page) => page.evaluate(() => document.getElementById("narrowing-card")?.dataset.nrState ?? null);
const cardCount = (page) => page.evaluate(() => document.querySelectorAll("#narrowing-card, [data-feature=narrowing_range]").length);

async function metrics(page) {
  return page.evaluate(() => {
    window.scrollTo(500, 0);
    const card = document.getElementById("narrowing-card");
    const box = card.getBoundingClientRect();
    // anything inside the card wider than the card, or poking out past its right edge
    const clipped = [...card.querySelectorAll("*")].filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && (r.right > box.right + 0.5 || r.left < box.left - 0.5 || el.scrollWidth > el.clientWidth + 1);
    }).map((el) => el.className || el.tagName);
    const note = card.querySelector(".nr-note");
    return {
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      scrollX: window.scrollX,
      clipped,
      noteFontPx: note ? parseFloat(getComputedStyle(note).fontSize) : null,
      noteColor: note ? getComputedStyle(note).color : null,
    };
  });
}

async function run() {
  const { server, port } = await startServer(ROOT);
  const browser = await chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });
  const base = `http://127.0.0.1:${port}`;
  const good = () => ({ body: forecastWith(narrowingBlock()) });

  try {
    console.log("\nFlag off (no ?ff=), valid block served: no card at all");
    {
      const { ctx, page } = await openPage(browser, base, { ff: "", getBody: good });
      await page.waitForTimeout(400);
      assert("no #narrowing-card and no [data-feature=narrowing_range]", (await cardCount(page)) === 0);
      await ctx.close();
    }

    console.log("\nFlag on, block absent / malformed / stale: nothing rendered");
    const nothing = {
      "block absent": undefined,
      "block malformed (string)": "nope",
      "block missing slots": (() => { const b = narrowingBlock(); delete b.slots; return b; })(),
      "block with a NaN-like price": (() => { const b = narrowingBlock(); b.slots[1].lo = "x"; return b; })(),
      "block 3 h 5 min old": narrowingBlock(Date.now(), 3 * 3600000 + 5 * 60000),
    };
    for (const [name, nb] of Object.entries(nothing)) {
      const { ctx, page } = await openPage(browser, base, { getBody: () => ({ body: forecastWith(nb) }) });
      await page.waitForTimeout(300);
      assert(`${name}: no card in the DOM`, (await cardCount(page)) === 0);
      await ctx.close();
    }

    console.log("\nFlag on, valid block, EN, 1280 px, Asia/Kolkata");
    {
      // The block is rebased to the real clock, so the expected local labels are derived from it here.
      const nb = narrowingBlock();
      const hhmm = (iso) => new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
      }).format(new Date(iso)) + " IST";
      const { ctx, page } = await openPage(browser, base, { getBody: () => ({ body: forecastWith(nb) }) });
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      const info = await page.evaluate(() => {
        const card = document.getElementById("narrowing-card");
        const rows = [...card.querySelectorAll(".nr-row")];
        return {
          tag: card.tagName,
          rows: rows.length,
          current: card.querySelectorAll("[aria-current]").length,
          currentIsLast: rows[rows.length - 1].classList.contains("nr-row--current") && rows[rows.length - 1].hasAttribute("aria-current"),
          live: [...card.querySelectorAll("[aria-live]")].map((e) => e.className),
          liveInsideCardOnly: document.querySelectorAll("#narrowing-card [aria-live]").length,
          rangeText: card.querySelector(".nr-range").textContent,
          lead: card.querySelector(".nr-lead").textContent,
          text: card.textContent,
          lefts: [...card.querySelectorAll(".nr-bar")].map((b) => Math.round(b.getBoundingClientRect().left)),
          widths: [...card.querySelectorAll(".nr-bar")].map((b) => Math.round(b.getBoundingClientRect().width)),
          ticks: [...card.querySelectorAll(".nr-tick")].map((b) => Math.round(b.getBoundingClientRect().left)),
          axis: card.querySelector(".nr-axis").textContent,
          position: (() => { const r = document.querySelector(".layout-right"); return r && r.firstElementChild === card; })(),
          labelledBy: card.getAttribute("aria-labelledby"),
          busy: card.getAttribute("aria-busy"),
        };
      });
      assert("card is a <section> mounted first in the right-hand column", info.tag === "SECTION" && info.position);
      assert("one row per slot (3)", info.rows === 3, `rows=${info.rows}`);
      assert("exactly one row marked current, and it is the last", info.current === 1 && info.currentIsLast);
      assert("aria-live exists only on the range line (1 element, .nr-range-line)", info.live.length === 1 && info.live[0] === "nr-range-line", JSON.stringify(info.live));
      assert("range text has both rupee ends, five digits", /14,000/.test(info.rangeText) && /14,120/.test(info.rangeText), info.rangeText);
      assert(`lead names the official-rate time in the visitor's zone (${hhmm(nb.target_fix_at)})`, info.lead.includes(hhmm(nb.target_fix_at)), info.lead);
      assert("rows show each slot's local time with the zone, and hours to the fix",
        nb.slots.every((s) => info.text.includes(hhmm(s.issue_at))) && /7\.8 h before the official rate/.test(info.text) && /1\.5 h before the official rate/.test(info.text),
        info.text.slice(0, 300));
      assert("axis end labels are the union's rupee values", /13,852/.test(info.axis) && /14,148/.test(info.axis), info.axis);
      assert("bars sit at different positions (moving centre is visible)", new Set(info.lefts).size === 3 && new Set(info.ticks).size === 3, `lefts=${info.lefts} ticks=${info.ticks}`);
      assert("the earliest bar spans the whole axis, the current one is narrower", info.widths[0] > info.widths[2], `widths=${info.widths}`);
      assert("coverage line shows (n=23 >= 10) with the measured counts", /In the last 23 live days the official rate landed inside the latest estimate's range 18 times\./.test(info.text));
      assert("says estimate, not a promise; no backtest / guarantee wording", /an estimate, not a promise/i.test(info.text) && !/guarantee|accurate|forecast to land|past days|backtest/i.test(info.text));
      assert("aria-labelledby points at the title; not busy", info.labelledBy === "nr-title" && info.busy === "false");
      await ctx.close();
    }

    console.log("\nFlag on, valid block, zone America/New_York: zone is named, not hard-coded");
    {
      const { ctx, page } = await openPage(browser, base, { timezoneId: "America/New_York", getBody: good });
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      const txt = await page.evaluate(() => document.getElementById("narrowing-card").textContent);
      assert("labels carry the New York zone (GMT-5 or EST), no IST", /GMT-5|EST/.test(txt) && !/IST/.test(txt), txt.slice(0, 200));
      await ctx.close();
    }

    console.log("\nLive record under 10 days: no coverage line");
    {
      const nb = narrowingBlock(); nb.live_record = { n: 9, k: 9 };
      const { ctx, page } = await openPage(browser, base, { getBody: () => ({ body: forecastWith(nb) }) });
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      const txt = await page.evaluate(() => document.getElementById("narrowing-card").textContent);
      assert("no 'live days' sentence at n=9", !/live days/.test(txt));
      await ctx.close();
    }

    for (const lang of ["en", "hi"]) {
      console.log(`\n360 px, ${lang.toUpperCase()}, five-digit prices: no sideways scroll, nothing clipped`);
      const { ctx, page } = await openPage(browser, base, { width: 360, lang, getBody: good });
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      const m = await metrics(page);
      assert(`page is exactly the viewport wide (${m.scrollWidth} vs ${m.clientWidth}), scrollX 0`, m.scrollWidth === m.clientWidth && m.scrollX === 0);
      assert("no element inside the card is wider than the card or scrolls internally", m.clipped.length === 0, JSON.stringify(m.clipped));
      if (lang === "hi") {
        const txt = await page.evaluate(() => document.getElementById("narrowing-card").innerText);
        const visible = txt.replace(/\bIST\b/g, "");
        assert("Hindi card has no English letters (zone abbreviation excepted)", !/[A-Za-z]/.test(visible), visible);
        assert("Hindi note is at least 14 px", m.noteFontPx >= 14, `font=${m.noteFontPx}px`);
        assert("Hindi note says it is an estimate, not a promise ('वादा नहीं')", /वादा नहीं/.test(visible));
      }
      await ctx.close();
    }

    console.log("\nLanguage switch keeps the live region (updated in place, so the change is announced)");
    {
      const { ctx, page } = await openPage(browser, base, { getBody: good });
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      await page.evaluate(() => { document.querySelector("#narrowing-card .nr-range-line").__marker = "kept"; });
      await page.selectOption("#lang-toggle", "hi");
      await page.waitForFunction(() => /अनुमानित/.test(document.querySelector("#narrowing-card .nr-lead")?.textContent ?? ""));
      const kept = await page.evaluate(() => document.querySelector("#narrowing-card .nr-range-line").__marker === "kept");
      assert("same .nr-range-line element after the language switch", kept);
      assert("still exactly one aria-live in the card", (await page.evaluate(() => document.querySelectorAll("#narrowing-card [aria-live]").length)) === 1);
      await ctx.close();
    }

    console.log("\nLoading state: skeleton hidden from assistive tech, text read once, nothing live");
    {
      let release;
      const gate = new Promise((r) => { release = r; });
      const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: "block" });
      const page = await ctx.newPage();
      await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
      await page.route("**/data/forecast.json*", async (route) => {
        await gate;
        await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(forecastWith(narrowingBlock())) });
      });
      await page.goto(`${base}/?ff=narrowing_range`, { waitUntil: "domcontentloaded" });
      await page.waitForSelector("#narrowing-card[data-nr-state=loading]", { timeout: 8000 });
      const info = await page.evaluate(() => {
        const card = document.getElementById("narrowing-card");
        return {
          busy: card.getAttribute("aria-busy"),
          skeletonHidden: card.querySelector(".nr-skeleton")?.getAttribute("aria-hidden") === "true",
          live: card.querySelectorAll("[aria-live], [role=status], [role=alert]").length,
          labels: card.querySelectorAll("[aria-label]").length,
          loadingSentences: (card.textContent.match(/Loading the latest estimate/g) || []).length,
        };
      });
      assert("aria-busy=true while loading", info.busy === "true");
      assert("skeleton is aria-hidden and unlabelled; the sentence appears once; no live region or status role",
        info.skeletonHidden && info.labels === 0 && info.loadingSentences === 1 && info.live === 0, JSON.stringify(info));
      release();
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 8000 });
      assert("loading gives way to the data state", true);
      await ctx.close();
    }

    console.log("\nEmpty state: valid block with no slot yet");
    {
      // 90 minutes from now is tomorrow in the evening, so work out from the clock whether the weekday belongs there
      const ist = (ms, o) => new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", ...o }).format(new Date(ms));
      for (const hours of [1.5, 24]) {
        const now = Date.now(), due = now + hours * 3600000;
        const nb = narrowingBlock(); nb.slots = []; nb.next_issue_at = new Date(due).toISOString();
        const { ctx, page } = await openPage(browser, base, { getBody: () => ({ body: forecastWith(nb) }) });
        await page.waitForSelector("#narrowing-card[data-nr-state=empty]", { timeout: 5000 });
        const txt = await page.evaluate(() => document.getElementById("narrowing-card").textContent);
        const day = ist(due, { dateStyle: "short" }) === ist(now, { dateStyle: "short" }) ? "" : `${ist(due, { weekday: "short" })} `;
        const said = `The next estimate is due around ${day}${ist(due, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} IST.`;
        assert(`says when the next estimate is due (${hours} h ahead), in local time with zone`, txt.includes(said), `${said} | ${txt}`);
        assert("does not say 'world price'", !/world price/i.test(txt));
        await ctx.close();
      }
      const nb2 = narrowingBlock(); nb2.slots = []; nb2.next_issue_at = null;
      const p2 = await openPage(browser, base, { getBody: () => ({ body: forecastWith(nb2) }) });
      await p2.page.waitForSelector("#narrowing-card[data-nr-state=empty]", { timeout: 5000 });
      const txt2 = await p2.page.evaluate(() => document.getElementById("narrowing-card").textContent);
      assert("no next time known: a neutral sentence", /It will appear here when the next estimate is ready\./.test(txt2));
      await p2.ctx.close();
    }

    console.log("\nError state, then Retry re-fetches");
    {
      let failing = true;
      const { ctx, page, counter } = await openPage(browser, base, {
        getBody: () => (failing ? { status: 500, body: { error: "boom" } } : good()),
      });
      await page.waitForSelector("#narrowing-card[data-nr-state=error]", { timeout: 5000 });
      const info = await page.evaluate(() => {
        const card = document.getElementById("narrowing-card");
        const alert = card.querySelector("[role=alert]");
        return {
          alertText: alert?.textContent ?? "",
          retry: !!card.querySelector("button.nr-retry"),
          live: card.querySelectorAll("[aria-live]").length,
          heroStillShows: document.getElementById("hero-price").textContent.trim().length > 1,
        };
      });
      assert("role=alert says the price above is unaffected", /The price above is unaffected/.test(info.alertText), info.alertText);
      assert("a Retry button exists; no aria-live anywhere in the error card", info.retry && info.live === 0);
      const before = counter.forecastRequests;
      failing = false;
      await page.focus("button.nr-retry");
      const focusRing = await page.evaluate(() => {
        const cs = getComputedStyle(document.querySelector("button.nr-retry"));
        return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0;
      });
      assert("Retry shows a visible focus ring", focusRing);
      await page.click("button.nr-retry");
      await page.waitForSelector("#narrowing-card[data-nr-state=data]", { timeout: 5000 });
      assert("Retry re-fetched forecast.json and the card now shows data", counter.forecastRequests > before, `requests ${before} -> ${counter.forecastRequests}`);
      await ctx.close();
    }
  } finally {
    await browser.close();
    server.close();
  }

  console.log(`\n${failures === 0 ? PASS : FAIL}  ${failures === 0 ? "All narrowing-range checks passed." : `${failures} check(s) failed.`}\n`);
  process.exit(failures === 0 ? 0 : 1);
}

run().catch((err) => { console.error(err); process.exit(1); });
