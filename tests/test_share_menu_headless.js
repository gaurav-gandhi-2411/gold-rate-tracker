// tests/test_share_menu_headless.js -- the header's one share control, driven in real Chromium.
//
// GG 2026-12-26: the separate in-page WhatsApp button is gone; the header share icon does it all.
//   - browser has the Web Share API: the native sheet opens with the hero's message, no menu;
//   - it has not: a small menu (WhatsApp, Copy link), usable by mouse, touch and keyboard;
//   - every share counts one cookieless event, and none at all under Do Not Track or GPC.
// Loads the REAL page in English and Hindi at 360, 390 and 1280 px. No request leaves the machine:
// goatcounter and wa.me are answered by the test itself, everything else is blocked.
//
// Run: node tests/test_share_menu_headless.js   (repo root; needs scraper/node_modules + Chromium)
//      SCREENSHOT_DIR=<dir> writes one screenshot per width x language, menu open.
//      HEADED=1 runs in a visible window; GRT_CHROME=<path> uses an installed browser.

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
    try {
      const file = path.join(root, urlPath === "/" ? "index.html" : urlPath);
      const data = readServed(file);
      res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream" });
      res.end(data);
    } catch {
      res.writeHead(404);
      res.end("Not found");
    }
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port })));
}

let failures = 0;
function assert(label, cond, detail = "") {
  console.log(`  ${cond ? "\x1b[32mPASS\x1b[0m" : "\x1b[31mFAIL\x1b[0m"}  ${label}${cond || !detail ? "" : " -- " + detail}`);
  if (!cond) failures++;
}

// native: undefined = no Web Share API; "ok" | "AbortError" | "NotAllowedError" = how share() settles.
async function open(browser, port, { width = 390, lang = "en", native, dnt = false, gpc = false } = {}) {
  const context = await browser.newContext({
    viewport: { width, height: 800 }, hasTouch: width < 1000, serviceWorkers: "block",
  });
  const events = [];
  const wa = [];
  await context.route("**/*", (route) => {
    const url = route.request().url();
    if (url.startsWith(`http://127.0.0.1:${port}/`)) return route.continue();
    if (url.includes(".goatcounter.com/count")) {
      const q = new URL(url).searchParams;
      if (q.get("e") === "true") events.push(q.get("p"));
      return route.fulfill({ status: 200, contentType: "image/gif", body: "" });
    }
    if (url.startsWith("https://wa.me/")) {
      wa.push(url);
      return route.fulfill({ status: 200, contentType: "text/html", body: "ok" });
    }
    return route.abort();
  });
  await context.addInitScript(({ lang, native, dnt, gpc }) => {
    localStorage.setItem("lang", lang);
    const def = (k, v) => Object.defineProperty(Navigator.prototype, k, { configurable: true, get: () => v });
    def("doNotTrack", dnt ? "1" : null);
    def("globalPrivacyControl", gpc);
    window.__shared = [];
    window.__copied = [];
    def("share", native === undefined ? undefined : async (d) => {
      window.__shared.push(d);
      if (native !== "ok") throw new DOMException("x", native);
    });
    def("clipboard", { writeText: async (s) => {
      if (window.__denyCopy) throw new DOMException("x", "NotAllowedError");
      window.__copied.push(s);
    } });
  }, { lang, native, dnt, gpc });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => /\d/.test(document.getElementById("hero-price")?.textContent || ""), null, { timeout: 20000 });
  const st = () => page.evaluate(() => ({
    open: !document.getElementById("share-menu").hidden,
    expanded: document.getElementById("share-btn").getAttribute("aria-expanded"),
    popup: document.getElementById("share-btn").getAttribute("aria-haspopup"),
    focus: document.activeElement?.id || "",
    shared: window.__shared, copied: window.__copied,
    toast: document.getElementById("share-toast").hidden ? "" : document.getElementById("share-toast").textContent,
  }));
  return { context, page, events, wa, errors, st, settle: () => page.waitForTimeout(150) };
}

const { server, port } = await startServer(ROOT);
const browser = await chromium.launch({
  headless: process.env.HEADED !== "1", args: LOCAL_ONLY_ARGS,
  ...(process.env.GRT_CHROME ? { executablePath: process.env.GRT_CHROME } : {}),
});
const HOME = `http://127.0.0.1:${port}/`;
try {
  for (const lang of ["en", "hi"]) {
    for (const width of [360, 390, 1280]) {
      console.log(`\nmenu: ${lang} ${width}px, no Web Share API`);
      const s = await open(browser, port, { lang, width });
      const { page } = s;
      assert("no share control outside the header", await page.evaluate(() => !document.querySelector("main .share-wa, .hero .share-wa, main #share-wa")));
      let v = await s.st();
      assert("closed at rest, announced as a menu button", !v.open && v.popup === "menu" && v.expanded === "false", JSON.stringify(v));
      await page.click("#share-btn");
      v = await s.st();
      assert("opens, expanded, first item focused", v.open && v.expanded === "true" && v.focus === "share-wa", JSON.stringify(v));
      const geo = await page.evaluate(() => {
        const r = (id) => document.getElementById(id).getBoundingClientRect();
        const m = r("share-menu");
        const top = (id) => { const b = r(id); return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)?.closest("[role=menuitem]")?.id; };
        return {
          inside: m.left >= 0 && m.right <= document.documentElement.clientWidth && m.bottom <= innerHeight,
          targets: ["share-btn", "share-wa", "share-copy"].map((id) => [Math.round(r(id).width), Math.round(r(id).height)]),
          onTop: top("share-wa") === "share-wa" && top("share-copy") === "share-copy",
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          copyText: document.getElementById("share-copy").textContent.trim(),
        };
      });
      assert("menu is inside the screen, on top, no sideways scroll", geo.inside && geo.onTop && geo.overflow <= 0, JSON.stringify(geo));
      assert("every target is at least 44 x 44 px", geo.targets.every(([w, h]) => w >= 44 && h >= 44), JSON.stringify(geo.targets));
      assert("Copy link is in the page's language", geo.copyText === (lang === "hi" ? "लिंक कॉपी करें" : "Copy link"), geo.copyText);
      if (process.env.SCREENSHOT_DIR) await page.screenshot({ path: path.join(process.env.SCREENSHOT_DIR, `${lang}-${width}.png`) });
      await page.click("#share-btn");
      assert("the button closes it again", !(await s.st()).open);
      assert("no page errors", s.errors.length === 0, s.errors.join("; "));
      await s.context.close();
    }
  }

  console.log("\nkeyboard");
  {
    const s = await open(browser, port);
    const { page } = s;
    await page.focus("#share-btn");
    await page.keyboard.press("Enter");
    const seq = [];
    for (const k of ["ArrowDown", "ArrowDown", "ArrowUp", "Home", "End"]) { await page.keyboard.press(k); seq.push((await s.st()).focus); }
    assert("arrows wrap, Home and End jump", seq.join() === "share-copy,share-wa,share-copy,share-wa,share-copy", seq.join());
    await page.keyboard.press("Escape");
    let v = await s.st();
    assert("Escape closes and returns focus to the button", !v.open && v.focus === "share-btn" && v.expanded === "false", JSON.stringify(v));
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    v = await s.st();
    assert("Tab closes and moves past the button", !v.open && v.focus !== "share-btn" && !["share-wa", "share-copy"].includes(v.focus), JSON.stringify(v));
    await page.click("#share-btn");
    await page.mouse.click(100, 500);
    assert("a tap outside closes it", !(await s.st()).open);
    await page.focus("#share-btn");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Space");
    await page.waitForTimeout(400);
    assert("Space activates the WhatsApp item", s.wa.length === 1, String(s.wa.length));
    await s.context.close();
  }

  console.log("\nWhatsApp and Copy link");
  {
    const s = await open(browser, port);
    const { page } = s;
    const price = await page.evaluate(() => document.getElementById("hero-price").textContent.match(/[\d,]{4,}/)[0]);
    await page.click("#share-btn");
    await page.click("#share-wa");
    await page.waitForTimeout(400);
    for (const p of s.context.pages()) if (p !== page) await p.close();
    await page.bringToFront();
    const text = s.wa.length ? new URL(s.wa[0]).searchParams.get("text") : "";
    assert("WhatsApp gets the figure on screen and the link", text.includes(price) && text.endsWith(HOME), JSON.stringify(text));
    assert("the menu closed", !(await s.st()).open);
    await page.click("#share-btn");
    await page.click("#share-copy");
    await s.settle();
    let v = await s.st();
    assert("Copy link copies the bare link and says so", v.copied.join() === HOME && v.toast === "Link copied!", JSON.stringify(v));
    // The second message lands while the first is fading out: it must not be hidden with it.
    await page.waitForFunction(() => !document.getElementById("share-toast").classList.contains("toast--visible"), null, { polling: 20 });
    assert("one event each", s.events.join() === "share-whatsapp,share-copy", s.events.join());
    await page.evaluate(() => {
      window.__denyCopy = true;
      document.getElementById("share-copy").click();
    });
    await page.waitForTimeout(400);
    v = await s.st();
    assert("a blocked clipboard says so and counts nothing", v.toast === "Could not copy the link" && s.events.length === 2, JSON.stringify(v));
    await s.context.close();
  }

  console.log("\nnative share sheet");
  {
    const s = await open(browser, port, { native: "ok" });
    const price = await s.page.evaluate(() => document.getElementById("hero-price").textContent.match(/[\d,]{4,}/)[0]);
    assert("the button is not announced as a menu", (await s.st()).popup === null);
    await s.page.click("#share-btn");
    await s.settle();
    const v = await s.st();
    assert("opens the sheet with the message and the link, no menu", !v.open && v.shared.length === 1 && v.shared[0].text.includes(price) && v.shared[0].url === HOME, JSON.stringify(v));
    assert("counts one event", s.events.join() === "share-native", s.events.join());
    await s.context.close();
  }
  for (const [native, opens] of [["AbortError", false], ["InvalidStateError", false], ["NotAllowedError", true]]) {
    const s = await open(browser, port, { native });
    await s.page.click("#share-btn");
    await s.settle();
    const v = await s.st();
    assert(`${native}: ${opens ? "falls back to the menu" : "no menu"}, nothing counted`, v.open === opens && s.events.length === 0, JSON.stringify(v));
    await s.context.close();
  }

  console.log("\nprivacy signals");
  for (const signal of ["dnt", "gpc"]) {
    const s = await open(browser, port, { [signal]: true });
    await s.page.click("#share-btn");
    await s.page.click("#share-copy");
    await s.settle();
    assert(`${signal}: sharing works, nothing is counted`, (await s.st()).copied.length === 1 && s.events.length === 0, s.events.join());
    await s.context.close();
  }
} finally {
  await browser.close();
  server.close();
}
console.log(failures ? `\n${failures} failed` : "\nall passed");
process.exit(failures ? 1 : 0);
