// The silver page must not jump while it loads. Its files arrive one by one; each used to open a section above the
// calculator and push the rest down (layout shift 0.54 on a phone, Lighthouse run 52833516259). Invented data only.
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("../scraper/node_modules/playwright");

const ROOT = path.join(__dirname, "..");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
const WAIT = { "silver_rate.json": 900, "silver_history.json": 300, "silver_movers.json": 1500, "prices.json": 0, "forecast.json": 0 }; // milliseconds
let readServed; // the shared invented files, moved to today
let mode = "ok"; // "ok", "none" (no data file), "hung" (the rate never comes), "noscript" (the page's own script is missing)

const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const name = url.split("/data/")[1];
  if (mode === "noscript" && /\/(silver|app)\.js$/.test(url)) return void res.writeHead(404).end();
  if (name) {
    if (mode === "hung" && name === "silver_rate.json") return;
    let body = null;
    if (mode !== "none" && name in WAIT) body = readServed(path.join(ROOT, "data", name));
    return void setTimeout(() => {
      res.writeHead(body ? 200 : 404, { "content-type": "application/json" });
      res.end(body || "");
    }, WAIT[name] || 0);
  }
  let file = path.join(ROOT, url);
  if (url.endsWith("/")) file = path.join(file, "index.html");
  fs.readFile(file, (err, buf) => {
    res.writeHead(err ? 404 : 200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(err ? "" : buf);
  });
});

let failed = 0;
const check = (ok, what) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
};

(async () => {
  ({ readServed } = await import("./helpers/site_data.js"));
  const { LOCAL_ONLY_ARGS } = await import("./helpers/local_only_browser.js");
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ args: LOCAL_ONLY_ARGS });
  const open = async (url, extra = {}) => {
    const ctx = await browser.newContext({ viewport: { width: 412, height: 823 }, serviceWorkers: "block", ...extra });
    const page = await ctx.newPage();
    // The chart library and the counters come from outside: a stand-in, late, and nothing else.
    await page.route((u) => u.hostname !== "127.0.0.1", async (r) => {
      if (!r.request().url().includes("chart.js")) return r.abort();
      await new Promise((d) => setTimeout(d, 500));
      return r.fulfill({
        contentType: "text/javascript",
        headers: { "access-control-allow-origin": "*" }, // refused by its integrity hash: the library never comes
        body: "window.Chart = class { constructor() { window.__charts = (window.__charts || 0) + 1; } destroy() {} };",
      });
    });
    await page.addInitScript(() => {
      window.__shift = 0;
      new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.__shift += e.value))).observe({ type: "layout-shift", buffered: true });
    });
    await page.goto(base + url);
    return page;
  };
  const loaded = (page) => page.waitForFunction(() => !document.querySelector("main[data-loading]"), null, { timeout: 15000 });

  for (const url of ["/silver/", "/hi/silver/"]) {
    mode = "ok";
    const page = await open(url);
    check(!(await page.isVisible("#silver-pay")), `${url}: before the data, nothing is drawn that would have to move`);
    check(await page.isVisible("#silver-body"), `${url}: the rate card is shown from the start`);
    await page.waitForSelector("#silver-movers", { state: "visible", timeout: 15000 }); // the slowest file
    await page.waitForTimeout(700);
    const shift = await page.evaluate(() => window.__shift);
    check(shift < 0.05, `${url}: layout shift ${shift.toFixed(4)} is under 0.05`);
    for (const id of ["silver-compare", "silver-movers", "section-trend", "silver-pay", "section-history", "section-info"]) {
      check(await page.isVisible(`#${id}`), `${url}: #${id} is shown after the load`);
    }
    await page.context().close();
  }

  mode = "none";
  let page = await open("/silver/");
  await loaded(page);
  check((await page.isVisible("#silver-pay")) && (await page.isVisible("#section-info")), "no file at all: the sections without data still appear");
  await page.context().close();

  mode = "ok";
  for (const id of ["silver-pay", "section-info"]) {
    page = await open(`/silver/#${id}`);
    await loaded(page);
    await page.waitForTimeout(500);
    const top = await page.evaluate((i) => Math.round(document.getElementById(i).getBoundingClientRect().top), id);
    check(top >= 0 && top < 200, `a link to #${id} ends with it at the top of the screen (${top} px down)`);
    await page.context().close();
  }

  page = await open("/silver/");
  await page.emulateMedia({ media: "print" });
  check((await page.isVisible("#silver-pay")) && (await page.locator("main[data-loading]").count()) === 1, "printed during the load, nothing is left blank");
  await page.context().close();

  // The reader's place survives a reload.
  page = await open("/silver/");
  await loaded(page);
  await page.waitForTimeout(500);
  await page.evaluate(() => window.scrollTo(0, 700));
  await page.waitForTimeout(300);
  await page.reload();
  await loaded(page);
  await page.waitForTimeout(700);
  const y = await page.evaluate(() => window.scrollY);
  check(y > 300, `a reload keeps the reader down the page (was 700, now ${Math.round(y)})`);
  await page.context().close();

  // A file that never comes, or a script that is missing, holds the rest back for 3 seconds, not for good.
  for (const m of ["hung", "noscript"]) {
    for (const reducedMotion of ["no-preference", "reduce"]) {
      mode = m;
      page = await open("/silver/", { reducedMotion });
      await page.waitForTimeout(4000);
      check((await page.isVisible("#silver-pay")) && (await page.isVisible("#section-info")), `${m}, motion ${reducedMotion}: the rest shows within 4 s`);
      await page.context().close();
    }
  }

  // The gold page's welcome panel sits above everything, so it must be there (or not) before app.js runs.
  mode = "noscript";
  for (const url of ["/", "/hi/"]) {
    page = await open(url);
    check(await page.isVisible("#first-visit-panel"), `${url}: the welcome panel does not wait for app.js`);
    const said = await page.textContent("#first-visit-panel p");
    check(/[\u0900-\u097F]/.test(said) === url.startsWith("/hi/"), `${url}: its first text is in the page's language`);
    await page.click("#first-visit-close");
    check(!(await page.isVisible("#first-visit-panel")), `${url}: its close button works before app.js`);
    await page.reload();
    check(!(await page.isVisible("#first-visit-panel")), `${url}: and is remembered`);
    await page.context().close();
    const localStorage = [{ name: "first-visit-dismissed", value: "1" }];
    page = await open(url, { storageState: { cookies: [], origins: [{ origin: base, localStorage }] } });
    check(!(await page.isVisible("#first-visit-panel")), `${url}: once dismissed, it is never drawn`);
    await page.context().close();
  }

  // On the gold page the main text is painted before the chart, the slow part, is drawn; a forecast file that is late
  // holds up the main text but not the chart. Someone who opens a link to a section further down gets the table and
  // the chart at once: filled in after the text, they moved the section 700 px away on a slow phone.
  mode = "ok";
  for (const [late, hash] of [[700, ""], [4000, ""], [700, "#section-info"]]) {
    WAIT["forecast.json"] = late;
    page = await browser.newPage({ viewport: { width: 412, height: 823 }, serviceWorkers: "block" });
    await page.route((u) => u.hostname !== "127.0.0.1", (r) => r.abort());
    await page.addInitScript(() => {
      const nothing = () => {};
      window.Chart = class {
        constructor() { window.__textAtChart ??= document.getElementById("verdict-reason").textContent.trim(); }
        destroy() {}
        update() {}
      };
      window.Chart.defaults = { font: {}, plugins: {} };
      window.Chart.register = nothing;
    });
    page.on("pageerror", (e) => console.log("page error:", e.message));
    await page.goto(base + "/hi/" + hash);
    await page.waitForFunction(() => window.__textAtChart !== undefined, null, { timeout: 15000 });
    const said = await page.evaluate(() => window.__textAtChart);
    const textFirst = late === 700 && !hash;
    check(textFirst === (said !== ""), textFirst ? "the main text is there before the chart is drawn"
      : hash ? "a link to a section further down: the chart does not wait for the text" : "a forecast file 4 s late does not hold the chart back");
    await page.context().close();
  }

  page = await open("/silver/", { javaScriptEnabled: false });
  check(await page.isVisible("#section-info"), "without JavaScript nothing is held back");
  await browser.close();
  server.close();
  console.log(failed ? `${failed} FAILED` : "all passed");
  process.exitCode = failed ? 1 : 0;
})();
