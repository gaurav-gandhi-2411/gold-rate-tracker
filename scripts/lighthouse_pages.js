// Throwaway: median of 5 mobile runs for each live page, printed as a table.
const { execSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const BASE = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/";
const PAGES = ["", "hi/", "silver/", "hi/silver/", "tools/", "hi/tools/"];
const med = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
for (const p of PAGES) {
  const rows = [];
  for (let i = 0; i < 5; i++) {
    const out = path.join(os.tmpdir(), `lh-${p.replace(/\W/g, "_")}-${i}.json`);
    try {
      execSync(
        `npx --no-install lighthouse ${JSON.stringify(BASE + p)} --output=json --output-path=${JSON.stringify(out)} ` +
          `--form-factor=mobile --screenEmulation.mobile --chrome-flags="--headless=new --no-sandbox" --quiet`,
        { cwd: path.join(__dirname, "..", "scraper"), stdio: ["ignore", "ignore", "inherit"], timeout: 120000 }
      );
      const r = JSON.parse(fs.readFileSync(out, "utf8"));
      const c = r.categories;
      const a = r.audits;
      if (c.performance.score === null) throw new Error("no performance score");
      rows.push({
        perf: c.performance.score * 100, a11y: c.accessibility.score * 100, bp: c["best-practices"].score * 100, seo: c.seo.score * 100,
        lcp: a["largest-contentful-paint"].numericValue, cls: a["cumulative-layout-shift"].numericValue, tbt: a["total-blocking-time"].numericValue,
        url: r.finalDisplayedUrl,
      });
    } catch (e) {
      console.log("RUN FAILED", p || "(home)", i, String(e.message).slice(0, 200));
    }
  }
  const m = (k) => (rows.length ? med(rows.map((r) => r[k])) : NaN);
  console.log(
    "RESULT", JSON.stringify({ page: p || "(home)", runs: rows.length, perf: m("perf"), perf_all: rows.map((r) => Math.round(r.perf)), a11y: m("a11y"), bp: m("bp"), seo: m("seo"), lcp_ms: Math.round(m("lcp")), cls: +m("cls").toFixed(4), tbt_ms: Math.round(m("tbt")), url: rows[0] && rows[0].url })
  );
}
