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
// GG 2026-12-06 (Edge on Windows, display scaling 100/125/150%): the same runs repeat at device scale
// factor 1, 1.25 and 1.5, and a second, pixel-level check opens every clip (overflow, clip-path,
// background-clip) and compares a screenshot of each heading's region with the as-rendered one: any
// difference means something cut the glyphs. At 125% and 150% the verdict headline (box 24 px) was cut on
// desktop width before 2026-12-05 in Edge 158 (reproduced, then fixed by #4367); this catches that class.
// The gradient hero price is exempt from the pixel check (opening background-clip changes its colour by
// design; its box is covered by the line-box check). The day-move verdict headline must fit one line at
// 390 px. SCREENSHOT lines and the exempt list are the only places this check is relaxed.
//
// Run: node tests/test_heading_room_headless.js   (repo root; needs scraper/node_modules + Chromium)
//      SCREENSHOT_DIR=<dir> writes one viewport screenshot per width x language.

import http from "node:http";
import path from "node:path";
import fs from "node:fs";
import { readServed } from "./helpers/site_data.js";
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
      const data = readServed(filePath);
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

// Pixel check: every heading-like element except the gradient hero price (see the header comment).
const PIXEL_SELECTOR = "h1:not(.hero-price),h2,h3,.app-title,#verdict-headline";
const OPEN_CLIPS = "*{overflow:visible !important;clip-path:none !important;-webkit-background-clip:border-box !important;background-clip:border-box !important;-webkit-text-fill-color:currentColor !important}";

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
    for (const dpr of [1, 1.25, 1.5]) {
    for (const lang of ["en", "hi"]) {
      for (const width of [390, 1280]) {
        console.log(`\n${lang} @ ${width}px, device scale ${dpr}`);
        const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, isMobile: width === 390, deviceScaleFactor: dpr, reducedMotion: "reduce" });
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

        // Pixel check: does anything cut a heading's glyphs? (opens every clip, compares screenshots)
        const cropped = [];
        const count = await page.evaluate((sel) => {
          return [...document.querySelectorAll(sel)].filter((e) => (e.textContent || "").trim() && e.getClientRects().length).length;
        }, PIXEL_SELECTOR);
        assert(`${count} headings in the pixel check (at least 5)`, count >= 5, `got ${count}`);
        for (let i = 0; i < count; i++) {
          // Scroll instantly (the page may set scroll-behavior: smooth) and let two frames pass, so the
          // region is measured and photographed at rest; a pair of as-rendered shots that disagree with
          // each other means the page was still moving, so that attempt is thrown away and retried.
          const region = () => page.evaluate(async ({ sel, i }) => {
            const el = [...document.querySelectorAll(sel)].filter((e) => (e.textContent || "").trim() && e.getClientRects().length)[i];
            el.scrollIntoView({ block: "center", behavior: "instant" });
            await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
            const r = el.getBoundingClientRect();
            return { x: Math.max(0, r.left - 16), y: Math.max(0, r.top - 16), width: Math.min(innerWidth, r.width + 32), height: r.height + 32, text: el.textContent.trim().slice(0, 30), cls: String(el.className).slice(0, 30) };
          }, { sel: PIXEL_SELECTOR, i });
          const shot = async (r) => page.screenshot({ clip: { x: r.x, y: r.y, width: r.width, height: r.height }, animations: "disabled" });
          let verdict = null;
          for (let attempt = 0; attempt < 4 && verdict === null; attempt++) {
            const a = await region();
            const shotA = await shot(a);
            const style = await page.addStyleTag({ content: OPEN_CLIPS });
            const b = await region();
            const shotB = await shot(b);
            await style.evaluate((s) => s.remove());
            const a2 = await region();
            const shotA2 = await shot(a2);
            if (shotA.equals(shotA2)) verdict = shotA.equals(shotB) ? null : { cropped: { text: a.text, cls: a.cls } };
            if (shotA.equals(shotA2) && shotA.equals(shotB)) verdict = { cropped: null };
          }
          assert(`heading ${i} reached a stable as-rendered picture`, verdict !== null);
          if (verdict && verdict.cropped) cropped.push(verdict.cropped);
        }
        assert("no heading's glyphs are cut by an overflow, clip or background-clip", cropped.length === 0, JSON.stringify(cropped));

        // The day-move verdict headline must fit on one line at 390 px (GG 2026-12-06).
        // Measured in place whatever today's data says: the string is put into the real element, then restored.
        const oneLine = await page.evaluate(() => {
          const el = document.getElementById("verdict-headline");
          if (!el || typeof t !== "function") return { present: false };
          const before = el.textContent;
          el.textContent = t("verdictHeadlineFlatDayMove");
          const lh = parseFloat(getComputedStyle(el).lineHeight);
          const lines = Math.round(el.getBoundingClientRect().height / lh);
          el.textContent = before;
          return { present: true, lines };
        });
        if (width === 390) {
          assert("the day-move verdict headline exists and fits on one line at 390 px", oneLine.present && oneLine.lines === 1, JSON.stringify(oneLine));
        }

        if (shotDir && dpr === 1) await page.screenshot({ path: path.join(shotDir, `headings-${lang}-${width}.png`) });
        await ctx.close();
      }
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
