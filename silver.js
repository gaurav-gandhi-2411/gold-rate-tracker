// silver.js -- /silver/ (and /hi/silver/, /ta/silver/): IBJA's latest silver 999 rate, its price chart and a cost
// sum. Never advice. A forecast of the next rate is shown only once it has passed its test (flag silver_forecast,
// ADR 088). The files are written by ml/silver.py and ml/silver_live.py. Loaded after common.js; the page's own
// colours are the silver tokens in style.css.

const SILVER_URL = "data/silver_rate.json";
const SILVER_HISTORY_URL = "data/silver_history.json";
const SILVER_NEXT_URL = "data/silver_forecast.json";
const SILVER_OLD_DAYS = 5; // IBJA's longest normal break (weekend plus holidays) in the four months to 2026-12-24
const SILVER_MAX_STEP = 0.15; // as in ml/silver.py: a step this big that the next day takes back is a wrong rate
let silverData = null;    // null: loading, false: not available
let silverHistory = null; // null: loading, false: not available, else [[ISO date, ₹ per kg], ...]
let silverNext = null;    // the forecast's file as it came, or null; silverNextFor decides whether it is shown
let silverRange = "30";
let silverChart = null;

const silverOn = (flag) => typeof isFeatureOn === "function" && isFeatureOn("silver_rate") && isFeatureOn(flag);
const isDay = (s) => typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s));

// The file if every field is what the page shows, else null. A rate dated after today is wrong, not new. Pure.
function silverValidate(d, nowMs = Date.now()) {
  const rate = (n) => Number.isFinite(n) && n > 0;
  if (!d || d.schema !== 1 || !isDay(d.date) || !["am", "pm"].includes(d.fix) || !rate(d.per_kg)) return null;
  if (silverAgeDays(d.date, nowMs) < 0) return null;
  const c = d.change;
  if (c !== null && !(c && Number.isFinite(c.per_kg) && c.per_kg < d.per_kg && isDay(c.since) && ["am", "pm"].includes(c.since_fix))) return null;
  return d;
}

// The chart's rows if the whole series is sound, else null: one day per row, oldest first, no weekend, nothing
// later than today, no lone spike. One bad row refuses the file; a chart with a day quietly left out would mislead. Pure.
function silverHistoryValidate(d, nowMs = Date.now()) {
  if (!d || d.schema !== 1 || d.fix !== "pm" || !Array.isArray(d.rows) || d.rows.length < 2) return null;
  const step = (a, b) => Math.abs(b[1] / a[1] - 1) > SILVER_MAX_STEP;
  const ok = d.rows.every((r, i, all) =>
    Array.isArray(r) && r.length === 2 && isDay(r[0]) && Number.isFinite(r[1]) && r[1] > 0
    && ![0, 6].includes(new Date(r[0]).getUTCDay())
    && silverAgeDays(r[0], nowMs) >= 0
    && (i === 0 || (all[i - 1][0] < r[0] && !(step(all[i - 1], r) && (i + 1 === all.length || step(r, all[i + 1]))))));
  return ok ? d.rows : null;
}

// Whole IST calendar days from the rate's date to now. Pure.
function silverAgeDays(date, nowMs = Date.now()) {
  const today = new Date(nowMs).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  return Math.round((Date.parse(today) - Date.parse(date)) / 86_400_000);
}

// { when, change }: the two lines under the rate, on the page and in a shared message. Pure.
function silverLines(d, nowMs = Date.now()) {
  // Only a change since an earlier day's same rate is shown: a file written before 2026-12-28 can hold a
  // change since the same day's morning.
  const c = d.change && d.change.since < d.date && d.change.since_fix === d.fix ? d.change : null;
  const since = c && sinceDayText(c.since, nowMs);
  const pct = c && Math.abs(100 * c.per_kg / (d.per_kg - c.per_kg));
  return {
    when: t(d.fix === "am" ? "silverWhenAm" : "silverWhenPm", { date: fmtDateShort(d.date, true) }),
    change: !c ? "" : c.per_kg === 0
      ? t("silverSame", { since })
      : t(c.per_kg > 0 ? "silverUp" : "silverDown", {
          delta: fmtINR(Math.abs(c.per_kg)),
          pct: pct < 0.05 ? "<0.1" : pct.toFixed(1), // a real change is never "0.0%"
          since,
        }),
  };
}

const silverSmallLine = (d) => {
  const small = (n) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return t("silverSmall", { ten: small(d.per_kg / 100), one: small(d.per_kg / 1000) });
};

function silverBody(d, nowMs = Date.now()) {
  if (d === null) return `<div class="calc-skeleton" aria-hidden="true"><div class="skeleton-line"></div></div>`;
  if (!d) return `<p class="calc-empty">${t("silverError")}</p>`;
  const age = silverAgeDays(d.date, nowMs);
  const { when, change } = silverLines(d, nowMs);
  const old = age > SILVER_OLD_DAYS;
  const note = old ? t("silverOld", { days: age }) : age > 0 ? t("silverLatest") : t("silverToday");
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  return `
    <p class="silver-rate" data-silver-per-kg="${d.per_kg}">₹${fmtINR(d.per_kg)} <span class="silver-unit">${t("silverPerKg")}</span></p>
    <p class="silver-small">${silverSmallLine(d)}</p>
    ${change ? `<p class="silver-change">${change}</p>` : ""}
    <p class="silver-when">${when}</p>
    <p class="calc-disclaimer${old ? " calc-error" : ""}" data-silver-note="${old ? "old" : age > 0 ? "latest" : "today"}">${note}</p>`;
}

function renderSilver() {
  const body = document.getElementById("silver-body");
  if (body) body.innerHTML = silverBody(silverData);
  renderSilverNext();
  renderSilverCost();
}

// ─── THE NEXT RATE (flag silver_forecast, ADR 088) ───────────────────────────

// The forecast if it is sound, was made from the very rate the page shows, and the rate it is for is not long
// overdue (`until`, set by ml/silver_live.py); else null. Pure.
function silverNextFor(file, rate, nowMs = Date.now()) {
  const f = file?.schema === 1 && file.forecast;
  const r = file?.record;
  if (!f || !rate || !r || f.base?.date !== rate.date || f.base?.fix !== rate.fix || f.base?.per_kg !== rate.per_kg) return null;
  if (!isDay(f.target?.date) || !["am", "pm"].includes(f.target?.fix) || !(nowMs <= Date.parse(f.until))) return null;
  const n = [f.low, f.per_kg, f.high, r.days, r.miss_pct, r.no_change_miss_pct, r.held_pct];
  if (!n.every((x) => Number.isFinite(x) && x > 0) || !(f.low < f.per_kg && f.per_kg < f.high)) return null;
  return { ...f, record: r };
}

function renderSilverNext() {
  const section = document.getElementById("silver-next-section");
  if (!section) return;
  const f = silverNextFor(silverNext, silverData);
  section.hidden = !f;
  document.getElementById("silver-scope").textContent = t(f ? "silverScopeLive" : "silverScope");
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  document.getElementById("silver-next").innerHTML = !f ? "" : `
    <p class="silver-next-rate" data-silver-next="${f.per_kg}">₹${fmtINR(f.per_kg)} <span class="silver-unit">${t("silverPerKg")}</span></p>
    <p class="silver-small">${t("silverNextRange", { low: fmtINR(f.low), high: fmtINR(f.high) })}</p>
    <p class="silver-when">${t(f.target.fix === "am" ? "silverWhenAm" : "silverWhenPm", { date: fmtDateShort(f.target.date, true) })}</p>
    <p class="calc-disclaimer">${t("silverNextRecord", { days: f.record.days, miss: f.record.miss_pct, hold: f.record.no_change_miss_pct, held: f.record.held_pct })}</p>
    <p class="calc-disclaimer">${t("silverNextNote")}</p>`;
}

// ─── WHAT X GRAMS COST ────────────────────────────────────────────────────────

const SILVER_GRAMS = [0.01, 1_000_000]; // less costs a rupee at most; more is a typing slip

// Pure: { metal, gst, total } in rupees at the given rate, or null for a weight outside SILVER_GRAMS.
function silverCost(grams, perKg) {
  if (!(grams >= SILVER_GRAMS[0] && grams <= SILVER_GRAMS[1]) || !Number.isFinite(perKg) || perKg <= 0) return null;
  const metal = grams * perKg / 1000;
  const gst = metal * CALC_GST_PCT / 100;
  return { metal, gst, total: metal + gst };
}

function renderSilverCost() {
  const out = document.getElementById("silver-cost");
  const input = document.getElementById("silver-grams");
  if (!out || !input) return;
  const grams = input.value.trim() === "" ? NaN : Number(input.value);
  const wrong = input.validity.badInput || grams < SILVER_GRAMS[0] || grams > SILVER_GRAMS[1];
  input.setAttribute("aria-invalid", String(wrong));
  const r = silverData ? silverCost(grams, silverData.per_kg) : null;
  if (!r) {
    out.innerHTML = `<p class="calc-empty">${t(silverData === false ? "silverError" : "calcEmptyState")}</p>`;
    return;
  }
  // Paise matter for a gram or two and are noise for a kilo.
  const rs = (n) => `₹${n.toLocaleString("en-IN", r.total < 10_000 ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { maximumFractionDigits: 0 })}`;
  const row = (label, value, cls = "") => `<div class="calc-result-row${cls}"><span>${label}</span><span>${value}</span></div>`;
  // XSS-safe: only formatted numbers and t() catalogue strings are interpolated.
  out.innerHTML = `
    <div class="calc-result-card">
      ${row(t("silverCalcMetal", { grams: grams.toLocaleString("en-IN") }), rs(r.metal))}
      ${row(t("calcRowGst", { pct: CALC_GST_PCT }), rs(r.gst))}
      ${row(t("calcRowTotal"), rs(r.total), " calc-result-row--total")}
    </div>`;
}

// ─── CHART (flag silver_history: the takedown switch, ADR 059) ────────────────

// The rows of the last `range` days, counted back from the newest rate. Pure.
function silverRows(rows, range) {
  if (range === "all") return rows;
  const from = Date.parse(rows[rows.length - 1][0]) - Number(range) * 86_400_000;
  return rows.filter((r) => Date.parse(r[0]) >= from);
}

// Where the time axis is labelled: the first and last shown day and up to max - 2 between, a quarter of the axis
// apart at least (closer, two dates run into each other on a phone). Pure.
function silverTicks(xs, max = 4) {
  const first = xs[0];
  const last = xs[xs.length - 1];
  if (last === first) return [first];
  const step = (last - first) / (max - 1);
  const near = (at) => xs.reduce((a, b) => (Math.abs(b - at) < Math.abs(a - at) ? b : a));
  const ticks = [first];
  for (let i = 1; i < max - 1; i++) {
    const x = near(first + i * step);
    if (Math.min(x - ticks[ticks.length - 1], last - x) >= (last - first) / 4) ticks.push(x);
  }
  return [...ticks, last];
}

function renderSilverChart() {
  const section = document.getElementById("silver-chart-section");
  if (!section) return;
  section.hidden = !silverOn("silver_history");
  if (section.hidden) return;
  const wrap = section.querySelector(".chart-wrap");
  const note = document.getElementById("silver-chart-note");
  const failed = silverHistory === false;
  wrap.hidden = failed || !chartLibAvailable();
  section.querySelector(".range-toggle").hidden = failed;
  note.textContent = failed ? t("silverChartError")
    : [t("silverChartNote"), silverHistory ? t("silverChartFrom", { date: fmtDateShort(silverHistory[0][0], true) }) : ""].join(" ").trim();
  if (silverChart) { silverChart.destroy(); silverChart = null; }
  if (wrap.hidden || !silverHistory) return;

  const rows = silverRows(silverHistory, silverRange);
  const points = rows.map(([d, y]) => ({ x: Date.parse(`${d}T17:00:00+05:30`), y })); // IBJA's afternoon rate
  const last = points.length - 1;
  const withYear = spansYears(points.map((p) => p.x));
  const { gold: line, axis, grid } = getChartColors(); // --gold is this page's silver
  const font = { family: "DM Sans", size: 11 };
  silverChart = new Chart(document.getElementById("silver-chart"), {
    type: "line",
    data: {
      datasets: [{
        label: t("silverHeading"),
        data: points,
        borderColor: line,
        backgroundColor: hexToRgba(line, 0.12),
        fill: true,
        borderWidth: 1.5,
        pointRadius: points.map((_, i) => (i === last ? 4 : 0)),
        pointHoverRadius: 4,
        pointBackgroundColor: line,
        pointBorderWidth: 0,
        tension: 0,
        spanGaps: CHART_MAX_JOIN_MS, // points further apart than this are not joined
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#1C2126", // dark in both modes, like the gold chart's
          borderColor: "#434D58",
          borderWidth: 1,
          titleColor: "#BCC5CF",
          bodyColor: "#EDF1F5",
          padding: 12,
          displayColors: false,
          callbacks: {
            title: (items) => (items.length ? fmtDateShort(rows[items[0].dataIndex][0], true) : ""),
            label: (c) => `₹${fmtINR(c.parsed.y)} ${t("silverPerKg")}`,
          },
        },
      },
      scales: {
        x: {
          type: "linear", // time, not one slot per row: a gap in the rates is as wide as it was long
          min: points[0].x,
          max: points[last].x,
          afterBuildTicks: (scale) => { scale.ticks = silverTicks(points.map((p) => p.x)).map((value) => ({ value })); },
          ticks: { color: axis, font, callback: (v) => chartTickLabel(v, withYear) },
          grid: { color: "transparent" },
          border: { color: grid },
        },
        y: {
          ticks: { color: axis, font, maxTicksLimit: 6, callback: (v) => "₹" + fmtINR(v) },
          grid: { color: hexToRgba(grid, 0.5) },
          border: { display: false },
        },
      },
    },
  });
}
if (PAGE === "silver") window.__onChartReady = renderSilverChart; // Chart.js is async and may come after the rates

function initSilverRange() {
  const buttons = [...document.querySelectorAll(".range-toggle button")];
  for (const btn of buttons) {
    btn.addEventListener("click", () => {
      silverRange = btn.dataset.range;
      for (const b of buttons) {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-selected", String(b === btn));
      }
      renderSilverChart();
    });
  }
}

// ─── PAGE ─────────────────────────────────────────────────────────────────────

// A failed re-fetch keeps what the page already shows.
async function loadSilver() {
  const get = async (flag, url, validate) => (silverOn(flag) ? validate(await loadJSON(url).catch(() => null)) : null);
  const [d, rows, next] = await Promise.all([
    get("silver_rate", SILVER_URL, silverValidate),
    get("silver_history", SILVER_HISTORY_URL, silverHistoryValidate),
    get("silver_forecast", SILVER_NEXT_URL, (x) => x),
  ]);
  if (d || !silverData) silverData = d || false;
  if (rows || !silverHistory) silverHistory = rows || false;
  silverNext = next || silverNext;
  renderSilver();
  renderSilverChart();
}

function applySilverLanguage(lang) {
  setLang(lang);
  applyStaticStrings();
  applyDevanagariFont();
  renderSilver();
  renderSilverChart();
  const toggle = document.getElementById("lang-toggle");
  if (toggle) toggle.value = lang;
}

// What a shared message says: what the page shows, never more.
function silverShareText(d, url, nowMs = Date.now()) {
  if (!d) return [t("silverPageTitle"), url].filter(Boolean).join("\n");
  const { when, change } = silverLines(d, nowMs);
  return [`${t("silverHeading")}: ₹${fmtINR(d.per_kg)} ${t("silverPerKg")}`, silverSmallLine(d), when, change, url].filter(Boolean).join("\n");
}

if (PAGE === "silver") (function initSilver() {
  applyStaticStrings();
  applyDevanagariFont();
  initLangToggle(applySilverLanguage);
  initHeaderShadow();
  initShare({ title: () => t("silverPageTitle"), text: (url) => silverShareText(silverData, url) });
  initSilverRange();
  document.getElementById("silver-grams")?.addEventListener("input", renderSilverCost);
  document.addEventListener("themechange", renderSilverChart); // a canvas keeps the colours it was drawn with
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") loadSilver(); });
  renderSilver();
  renderSilverChart();
  loadSilver();
})();
