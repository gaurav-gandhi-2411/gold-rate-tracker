// Throwaway: median of 7 mobile Lighthouse runs of a checked-out site served locally (gzip, like Pages). node lighthouse_local.js SITE
const { execFileSync } = require("node:child_process");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const site = path.resolve(process.argv[2]);
const med = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
// its own process: execFileSync would block a server in this one
const server = spawn(process.execPath, ["-e", `
const http=require("node:http"),fs=require("node:fs"),path=require("node:path"),zlib=require("node:zlib");
function late(b){let h=b.toString();const tags=[];const take=(re)=>{h=h.replace(re,(m)=>{tags.push([m.match(/src="([^"]+)"/)[1],m.match(/integrity="([^"]+)"/)[1],m.match(/onload="([^"]+)"/)[1]]);return "";});};
take(/<script src="https:\\/\\/cdn\\.jsdelivr[^>]*><\\/script>/);if(process.env.LATE==="both")take(/<script src="https:\\/\\/browser\\.sentry[^>]*><\\/script>/);
if(!tags.length)throw new Error("no tag");
const js="<script>(function(){var t="+JSON.stringify(tags)+",v=0;(function w(){var e=document.getElementById('verdict-reason');if((e&&e.textContent.trim())||++v>200){requestAnimationFrame(function(){setTimeout(function(){t.forEach(function(x){var s=document.createElement('script');s.src=x[0];s.integrity=x[1];s.crossOrigin='anonymous';s.onload=new Function(x[2]);document.head.appendChild(s);});},0);});}else setTimeout(w,25);})();})();<"+"/script></body>";
return Buffer.from(h.replace("</body>",js));}
const T={".html":"text/html; charset=utf-8",".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".json":"application/json",".webmanifest":"application/manifest+json",".svg":"image/svg+xml",".png":"image/png",".woff2":"font/woff2"};
http.createServer((q,s)=>{let u=decodeURIComponent(q.url.split("?")[0]).replace(/^\\/gold-rate-tracker/,"");if(u.endsWith("/"))u+="index.html";
const f=path.join(${JSON.stringify(site)},u);if(!f.startsWith(${JSON.stringify(site)})||!fs.existsSync(f)||fs.statSync(f).isDirectory()){s.writeHead(404);return s.end();}
const e=path.extname(f),h={"Content-Type":T[e]||"application/octet-stream","Cache-Control":"max-age=600"};let b=fs.readFileSync(f);if(e===".html"&&process.env.LATE!=="no"&&/^\\/(hi\\/)?index\\.html$/.test(u))b=late(b);
if(![".png",".woff2"].includes(e)){h["Content-Encoding"]="gzip";b=zlib.gzipSync(b);}s.writeHead(200,h);s.end(b);}).listen(8123,"127.0.0.1");`], { stdio: "inherit" });
setTimeout(() => {
  for (const p of ["hi/", "", "hi/silver/"]) {
    const rows = [];
    let last;
    for (let i = 0; i < 7; i++) {
      const out = path.join(os.tmpdir(), `lh-${i}.json`);
      try {
        execFileSync("npx", ["--no-install", "lighthouse", `http://127.0.0.1:8123/gold-rate-tracker/${p}`, "--only-categories=performance", "--output=json", `--output-path=${out}`,
          "--form-factor=mobile", "--screenEmulation.mobile", "--chrome-flags=--headless=new --no-sandbox", "--quiet"],
        { cwd: path.join(__dirname, "..", "scraper"), stdio: ["ignore", "ignore", "inherit"], timeout: 120000 });
        const r = JSON.parse(fs.readFileSync(out, "utf8"));
        const a = r.audits;
        const v = (k) => a[k].numericValue;
        rows.push({ perf: Math.round(r.categories.performance.score * 100), fcp: v("first-contentful-paint"), si: v("speed-index"), lcp: v("largest-contentful-paint"), tbt: v("total-blocking-time"), cls: v("cumulative-layout-shift") });
        last = r;
      } catch (e) { console.log("RUN FAILED", p, i, String(e.message).slice(0, 200)); }
    }
    const m = (k) => med(rows.map((r) => r[k]));
    console.log("RESULT", JSON.stringify({ page: p || "home", n: rows.length, perf: m("perf"), all: rows.map((r) => r.perf), fcp: Math.round(m("fcp")), si: Math.round(m("si")), lcp: Math.round(m("lcp")), tbt: Math.round(m("tbt")), cls: +m("cls").toFixed(3) }));
    if (!last) continue;
    const req = last.audits["network-requests"].details.items.filter((x) => x.transferSize).sort((x, y) => y.transferSize - x.transferSize).slice(0, 16);
    for (const x of req) console.log("REQ", p || "home", Math.round(x.transferSize / 1024) + "kB", x.priority, Math.round(x.networkRequestTime) + "-" + Math.round(x.networkEndTime), x.url.slice(-60));
    for (const [k, a] of Object.entries(last.audits)) if (a.metricSavings && Object.values(a.metricSavings).some((x) => x >= 50)) console.log("SAVE", p || "home", k, JSON.stringify(a.metricSavings));
    const n = JSON.stringify(last.audits["lcp-breakdown-insight"] || last.audits["largest-contentful-paint-element"] || {}).slice(0, 900);
    console.log("LCP", p || "home", n);
  }
  server.kill();
}, 1500);
