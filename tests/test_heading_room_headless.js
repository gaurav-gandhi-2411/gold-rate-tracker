// tests/test_heading_room_headless.js -- no heading's text box may be shorter than its glyphs.
//
// GG 2026-12-05: descenders ("g" in "good", "moving") looked cropped on headings. The cause is a text
// box shorter than the font's own line box: a glyph that reaches outside the box is cut off wherever
// the box clips (`background-clip: text`, `overflow: hidden`, a card edge) and sits on its neighbour
// elsewhere. This test loads the REAL index.html / style.css in headless Chromium, English and Hindi
// (Devanagari marks are taller), at 390 and 1280 px, and measures every heading-like element: the
// height of one line of its box must be at least the font's line box (ascent + descent from
// canvas.measureText for the element's own computed font, fontBoundingBox*) for its own text.
// A synthetic element with line-height 0.5 proves the check itself fails when it should.
//
// Run: node tests/test_heading_room_headless.js   (repo root; needs scraper/node_modules + Chromium)
//      SCREENSHOT_DIR=<dir> writes one viewport screenshot per width x language.

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import pkg from "../scraper/node_modules/playwright/index.js";
import { LOCAL_ONLY_ARGS } from "./helpers/local_only_browser.js";
const { chromium } = pkg;

const ROOT = path.resolve(process.env.SITE_ROOT || ".");
const MIME = {
  ".html": "text/html", ".js": "application/javascript", ".css": "text/css",
  ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml",
  ".webmanifest": "application/manifest+json", ".woff2": "font/woff2",
};

function startServer(root) {
  const server = http.createServer((req, res) => {
    const urlPath = req.url.split("?")[0];
    const filePath = path.join(root, urlPath === "/" ? "index.html" : urlPath);
    try {
      const data = fs.readFileSync(filePath);
      res.writeHead(200, { "Content-Type": MIME[path.extname(filePath)] || "application/octet-stream" });
      res.end(data);
    } catch {
      res.writeHead(404);
      res.end("Not found");
    }
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port })));
}

// Runs in the page. Returns one record per heading-like element whose line box is too short.
function measureHeadings() {
  const SELECTOR = "h1,h2,h3,h4,.app-title,.hero-price,#verdict-headline,[data-heading-probe]";
  const ctx = document.createElement("canvas").getContext("2d");
  const bad = [];
  let checked = 0;
  for (const el of document.querySelectorAll(SELECTOR)) {
    const text = (el.textContent || "").trim();
    if (!text || el.getClientRects().length === 0) continue;
    const cs = getComputedStyle(el);
    ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    const m = ctx.measureText(text.slice(0, 60));
    const need = m.fontBoundingBoxAscent + m.fontBoundingBoxDescent;
    const lh = cs.lineHeight === "normal" ? need : parseFloat(cs.lineHeight);
    const box = el.getBoundingClientRect().height;
    const lines = Math.max(1, Math.round(box / lh));
    const perLine = box / lines;
    checked++;
    if (perLine < need - 0.5) {
      bad.push({ tag: el.tagName, cls: String(el.className).slice(0, 30), text: text.slice(0, 24), perLine: +perLine.toFixed(1), need: +need.toFixed(1) });
    }
  }
  return { checked, bad };
}

const PASS = "\x1b[32mPASS\x1b[0m";
const FAIL = "\x1b[31mFAIL\x1b[0m";
let failures = 0;
function assert(label, cond, detail = "") {
  if (cond) console.log(`  ${PASS}  ${label}`);
  else { console.log(`  ${FAIL}  ${label}${detail ? " -- " + detail : ""}`); failures++; }
}

async function run() {
  const { server, port } = await startServer(ROOT);
  const browser = await chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });
  const shotDir = process.env.SCREENSHOT_DIR;
  if (shotDir) fs.mkdirSync(shotDir, { recursive: true });
  try {
    for (const lang of ["en", "hi"]) {
      for (const width of [390, 1280]) {
        console.log(`\n${lang} @ ${width}px`);
        const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, isMobile: width === 390, deviceScaleFactor: 1, reducedMotion: "reduce" });
        const page = await ctx.newPage();
        await page.addInitScript((lang) => {
          try { localStorage.setItem("lang", lang); localStorage.setItem("first-visit-dismissed", "1"); } catch {}
        }, lang);
        await page.goto(`http://127.0.0.1:${port}/`, { waitUntil: "networkidle" });
        await page.evaluate(() => document.fonts.ready);
        await page.waitForSelector("h2", { state: "attached" });

        const res = await page.evaluate(measureHeadings);
        assert(`${res.checked} heading-like elements measured (at least 6)`, res.checked >= 6, `got ${res.checked}`);
        assert("no heading box is shorter than its font's line box", res.bad.length === 0, JSON.stringify(res.bad));

        // The check must fail on a deliberately too-short box (guards the check against going blind).
        const probe = await page.evaluate((fn) => {
          const el = document.createElement("h2");
          el.setAttribute("data-heading-probe", "1");
          el.style.cssText = "line-height:0.5;font-size:22px;margin:0";
          el.textContent = "Probe good moving";
          document.body.appendChild(el);
          const out = new Function(`return (${fn})()`)();
          el.remove();
          return out.bad.some((b) => b.text.startsWith("Probe"));
        }, measureHeadings.toString());
        assert("a deliberately short box (line-height 0.5) IS detected", probe === true);

        if (shotDir) await page.screenshot({ path: path.join(shotDir, `headings-${lang}-${width}.png`) });
        await ctx.close();
      }
    }
  } finally {
    await browser.close();
    server.close();
  }
  if (failures > 0) { console.log(`\n${failures} failure(s)`); process.exit(1); }
  console.log("\nall heading-room checks passed");
}

run().catch((e) => { console.error(e); process.exit(1); });
