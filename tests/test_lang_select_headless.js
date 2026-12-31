// tests/test_lang_select_headless.js -- the header's language list on the REAL page, headless Chromium: it offers
// English and Hindi and nothing else, each switches in place on / and on /hi/, and the choice is remembered.
//
// Run: node tests/test_lang_select_headless.js   (from repo root; needs scraper/node_modules)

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
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await pkg.chromium.launch({ headless: true, args: LOCAL_ONLY_ARGS });
const ctx = await browser.newContext({ viewport: { width: 360, height: 800 }, serviceWorkers: "block", locale: "en-IN" });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());

const FOOTER = { en: "Not financial advice", hi: "सलाह नहीं" };
const now = async () => ({ path: new URL(page.url()).pathname, lang: await page.evaluate(() => document.documentElement.lang),
  chosen: await page.inputValue("#lang-toggle"), footer: await page.textContent('[data-i18n="footerMuted"]') });
async function choose(lang, wantPath) {
  await page.selectOption("#lang-toggle", lang);
  await page.waitForTimeout(1200);
  const s = await now();
  check(`choosing ${lang} shows ${lang} at ${wantPath}`,
    s.path === wantPath && s.lang === lang && s.chosen === lang && s.footer.includes(FOOTER[lang]), s);
}

await page.goto(`${base}/`, { waitUntil: "load" });
await page.waitForTimeout(800);
await choose("hi", "/");
await choose("en", "/");
await choose("hi", "/");
await page.reload();
await page.waitForTimeout(800);
check("the choice is remembered", (await now()).lang === "hi" && (await now()).chosen === "hi", await now());
await page.goto(`${base}/hi/`);
await page.waitForTimeout(800);
await choose("en", "/hi/");
await choose("hi", "/hi/");
check("only English and Hindi are offered",
  (await page.locator("#lang-toggle option").allTextContents()).join() === "EN,हिं", await page.locator("#lang-toggle").innerHTML());
check("no page links to a language that is not offered", !(await page.content()).includes("/ta/"));

await page.goto(`${base}/how-we-know.html`);
await page.waitForTimeout(800);
const know = () => page.evaluate(() => [document.getElementById("hwk-lang-toggle").value, document.documentElement.lang, document.getElementById("hwk-heading").textContent]);
const inHindi = await know();
await page.selectOption("#hwk-lang-toggle", "en");
const inEnglish = await know();
check("How we know has the same list: it names the page's language and switches it",
  inHindi[0] === "hi" && inHindi[1] === "hi" && /[\u0900-\u097F]/.test(inHindi[2]) && inEnglish.join() === "en,en,How we know", [inHindi, inEnglish]);
check("no page errors", !errors.length, errors);

await browser.close();
server.close();
console.log(failures ? `\n${failures} FAILED` : "\nAll language list checks passed");
process.exit(failures ? 1 : 0);
