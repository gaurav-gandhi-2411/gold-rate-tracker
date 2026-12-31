// silver.js -- /silver/ (and /hi/silver/): IBJA's latest silver 999 rate, its price chart and a cost
// sum. A published rate only: no forecast and no advice. The files are written by ml/silver.py. Loaded after
// common.js; the page's own colours are the silver tokens in style.css.

const SILVER_URL = "data/silver_rate.json";
const SILVER_HISTORY_URL = "data/silver_history.json";
const SILVER_MOVERS_URL = "data/silver_movers.json"; // ml/silver_movers.py
const SILVER_SHOP_URL = "data/silver_shop.json"; // asked for only while the flag silver_shop_price is on
const SILVER_SHOP_DAYS = 4; // as in ml/silver_shop.py: an older listed rate is not shown
const SILVER_OLD_DAYS = 5; // IBJA's longest normal break (weekend plus holidays) in the four months to 2026-12-24
const SILVER_MAX_STEP = 0.15; // as in ml/silver.py: a step this big that the next day takes back is a wrong rate
let silverData = null;    // null: loading, false: not available
let silverShop = false;   // false: none, else the shop's listed rate
let silverMovers = false; // false: none, else the 30-day changes
let silverHistory = null; // null: loading, false: not available, else [[ISO date, ₹ per kg], ...]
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

// One jeweller's listed rate if every field is sound and it is at most SILVER_SHOP_DAYS old, else null. Pure.
function silverShopValidate(d, nowMs = Date.now()) {
  if (!d || d.schema !== 1 || d.purity !== "999" || !isDay(d.date) || !Number.isFinite(d.per_g) || d.per_g < 10 || d.per_g >= 10000) return null; // rupees per gram
  const age = silverAgeDays(d.date, nowMs);
  return age >= 0 && age <= SILVER_SHOP_DAYS ? d : null;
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

// The 30-day changes if every field is sound and the later date is recent, else null. Pure.
function silverMoversValidate(d, nowMs = Date.now()) {
  const pct = (n) => Number.isFinite(n) && Math.abs(n) < 100;
  if (!d || d.schema !== 1 || !isDay(d.from) || !isDay(d.to) || d.from >= d.to) return null;
  if (![d.ibja_pct, d.silver_usd_pct, d.usd_inr_pct].every(pct)) return null;
  const age = silverAgeDays(d.to, nowMs);
  return age >= 0 && age <= SILVER_OLD_DAYS ? d : null;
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

function silverShopBody(d, nowMs = Date.now()) {
  const two = (n) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  return `
    <h2 class="silver-kind">${t("silverShopHeading")}</h2>
    <p class="silver-rate">₹${two(d.per_g)} <span class="silver-unit">${t("silverShopPerG")}</span></p>
    <p class="silver-small">${t("silverShopSmall", { ten: two(d.per_g * 10), kg: fmtINR(d.per_g * 1000) })}</p>
    <p class="silver-when">${t("silverShopSource", { date: fmtDateShort(d.date, true) })}</p>
    <p class="calc-disclaimer">${t(silverAgeDays(d.date, nowMs) > 0 ? "silverShopLatest" : "silverShopToday")} ${t("silverShopGst")}</p>`;
}

// With a shop's rate it is the headline and IBJA's is the reference below it; without one, IBJA's alone.
function renderSilver() {
  const body = document.getElementById("silver-body");
  const shop = document.getElementById("silver-shop");
  if (body) {
    const ref = silverShop ? `<h2 class="silver-kind">${t("silverRefHeading")}</h2><p class="calc-disclaimer">${t("silverSource")}</p>` : "";
    body.innerHTML = ref + silverBody(silverData);
    body.classList.toggle("silver-ref", Boolean(silverShop));
    document.getElementById("silver-source").hidden = Boolean(silverShop);
    shop.hidden = !silverShop;
    shop.innerHTML = silverShop ? silverShopBody(silverShop) : "";
  }
  renderSilverCost();
}

// ─── AGAINST THE LAST 7 AND 30 DAYS (the chart's rates; same flag) ────────────

// The newest afternoon rate against the averages of the 7 and 30 days up to it (that rate included, as on the
// gold page) and the lowest rate of those 30 days. A figure is null with fewer than two rates in its window. Pure.
function silverCompare(rows) {
  const [day, now] = rows[rows.length - 1];
  const against = (days) => {
    const v = silverRows(rows, days).map((r) => r[1]);
    return v.length > 1 ? now - Math.round(v.reduce((a, b) => a + b, 0) / v.length) : null;
  };
  const low = silverRows(rows, 30).reduce((a, b) => (b[1] <= a[1] ? b : a));
  return { day, now, vs7: against(7), vs30: against(30), low };
}

// The newest rate and the one a week before it: the last rate that is at least 7 and at most 11 days older, so a
// week of holidays gives no line rather than a longer "week". Pure.
function silverWeek(rows) {
  const last = rows[rows.length - 1];
  const age = (r) => (Date.parse(last[0]) - Date.parse(r[0])) / 86_400_000;
  const first = rows.filter((r) => age(r) >= 7 && age(r) <= 11).pop();
  return first ? { first, last, change: last[1] - first[1] } : null;
}

// "Over the last week silver rose by ...": what happened, never what to do. Pure.
function silverWeekText(rows) {
  const w = silverWeek(rows);
  if (!w) return "";
  const withYear = spansYears([w.first[0], w.last[0]].map((d) => Date.parse(d)));
  const pct = Math.abs(100 * w.change / w.first[1]);
  return t(w.change > 0 ? "silverWeekUp" : w.change < 0 ? "silverWeekDown" : "silverWeekSame", {
    delta: fmtINR(Math.abs(w.change)), pct: pct < 0.05 ? "<0.1" : pct.toFixed(1),
    from: fmtINR(w.first[1]), to: fmtINR(w.last[1]),
    d1: fmtDateShort(w.first[0], withYear), d2: fmtDateShort(w.last[0], withYear),
  });
}

function renderSilverCompare() {
  const section = document.getElementById("silver-compare");
  if (!section) return;
  section.hidden = !silverOn("silver_history") || !silverHistory;
  if (section.hidden) return;
  const c = silverCompare(silverHistory);
  const above = c.now - c.low[1];
  const sign = (d) => (d === null ? "—" : `${d < 0 ? "−" : d > 0 ? "+" : ""}₹${fmtINR(Math.abs(d))}`);
  const avg = (d) => (d === null ? t("cmpNotEnoughData") : t(d < 0 ? "silverCmpBelow" : d > 0 ? "silverCmpAbove" : "silverCmpAt"));
  const card = (id, label, value, sub) => `<div class="comparison-card" id="${id}"><div class="cmp-label">${label}</div>
      <div class="cmp-value">${value}</div><div class="cmp-sub">${sub}</div></div>`;
  const week = silverWeekText(silverHistory);
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  section.innerHTML = `
    <div class="comparison-cards">
      ${card("silver-cmp-7", t("cmpHeading7d"), sign(c.vs7), avg(c.vs7))}
      ${card("silver-cmp-30", t("cmpHeading30d"), sign(c.vs30), avg(c.vs30))}
      ${card("silver-cmp-low", t("cmpHeadingFloor"), sign(above), above ? t("silverCmpLow", { date: fmtDateShort(c.low[0]) }) : t("silverCmpAtLow"))}
    </div>
    <p class="section-karat-note chart-source-note">${t("silverCmpNote", { date: fmtDateShort(c.day) })}</p>
    ${week ? `<p class="silver-week" id="silver-week">${week}</p>` : ""}`;
}

// ─── WHAT'S MOVING THE PRICE (computed by ml/silver_movers.py) ────────────────

// What moved, never what comes next. Pure.
function silverMoversText(d) {
  const size = (n) => Math.abs(n).toFixed(1);
  const [d1, d2] = [d.from, d.to].map((x) => fmtDateShort(x, spansYears([d.from, d.to].map((y) => Date.parse(y)))));
  const usd = d.silver_usd_pct, inr = d.usd_inr_pct;
  return [
    t(usd > 0 ? "silverMovUsdUp" : usd < 0 ? "silverMovUsdDown" : "silverMovUsdSame", { d1, d2, pct: size(usd) }),
    t(inr > 0 ? "silverMovInrWeak" : inr < 0 ? "silverMovInrStrong" : "silverMovInrSame", { pct: size(inr) }),
    t("silverMovIbja", { change: `${d.ibja_pct > 0 ? "+" : d.ibja_pct < 0 ? "−" : ""}${size(d.ibja_pct)}%` }),
  ].join(" ");
}

function renderSilverMovers() {
  const section = document.getElementById("silver-movers");
  if (!section) return;
  section.hidden = !silverMovers;
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  document.getElementById("silver-movers-body").innerHTML = silverMovers
    ? `<p class="driver-state">${silverMoversText(silverMovers)}</p><p class="calc-disclaimer">${t("silverMovNote")}</p>` : "";
}

// ─── HOW MUCH WOULD YOU PAY ───────────────────────────────────────────────────

const SILVER_GRAMS = [0.01, 1_000_000]; // less costs a rupee at most; more is a typing slip

const SILVER_MAKING_MAX = { pct: 100, perGram: 10_000 }; // more is a typing slip

// Pure: { metal, making, gst, total } in rupees at IBJA's rate for 999 silver, or null for a value out of range.
// GST is on the metal and the making charge together (docs/GST_ON_JEWELLERY.md).
function silverCost(grams, perKg, { purity = 999, making = 0, unit = "pct" } = {}) {
  if (!(grams >= SILVER_GRAMS[0] && grams <= SILVER_GRAMS[1]) || !Number.isFinite(perKg) || perKg <= 0) return null;
  if (!(making >= 0 && making <= SILVER_MAKING_MAX[unit]) || ![999, 925].includes(purity)) return null;
  const metal = grams * perKg / 1000 * purity / 999;
  const charge = unit === "pct" ? metal * making / 100 : grams * making;
  const gst = (metal + charge) * CALC_GST_PCT / 100;
  return { metal, making: charge, gst, total: metal + charge + gst };
}

function renderSilverCost() {
  const out = document.getElementById("silver-cost");
  const input = document.getElementById("silver-grams");
  if (!out || !input) return;
  const grams = input.value.trim() === "" ? NaN : Number(input.value);
  const wrong = input.validity.badInput || grams < SILVER_GRAMS[0] || grams > SILVER_GRAMS[1];
  input.setAttribute("aria-invalid", String(wrong));
  const field = document.getElementById("silver-making");
  const unit = document.getElementById("silver-making-unit").value;
  const purity = Number(document.getElementById("silver-purity").value);
  const making = field.value.trim() === "" ? 0 : Number(field.value);
  const wrongMaking = field.validity.badInput || !(making >= 0 && making <= SILVER_MAKING_MAX[unit]);
  field.setAttribute("aria-invalid", String(wrongMaking));
  if (wrongMaking && silverData) {
    out.innerHTML = `<p class="calc-empty">${t("silverMakingInvalid", { max: unit === "pct" ? "100%" : `₹${fmtINR(SILVER_MAKING_MAX.perGram)}` })}</p>`;
    return;
  }
  const r = silverData ? silverCost(grams, silverData.per_kg, { purity, making, unit }) : null;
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
      ${row(t("silverCalcMetal", { grams: grams.toLocaleString("en-IN"), purity }), rs(r.metal))}
      ${r.making ? row(unit === "pct" ? t("calcRowMakingWithPct", { pct: making }) : t("calcRowMaking"), rs(r.making)) : ""}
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
  const section = document.getElementById("section-trend");
  if (!section) return;
  section.hidden = !silverOn("silver_history");
  if (section.hidden) return;
  const wrap = section.querySelector(".chart-wrap");
  const note = document.getElementById("silver-chart-note");
  // Offline the chart library is not there: once the page has finished loading, say so.
  const failed = silverHistory === false || (!chartLibAvailable() && document.readyState === "complete");
  wrap.hidden = failed; // while the library is on its way the box keeps its place, empty
  section.querySelector(".range-toggle").hidden = failed;
  note.textContent = failed ? t("silverChartError")
    : [t("silverChartNote"), silverHistory ? t("silverChartFrom", { date: fmtDateShort(silverHistory[0][0], true) }) : ""].join(" ").trim();
  if (silverChart) { silverChart.destroy(); silverChart = null; }
  if (wrap.hidden || !silverHistory || !chartLibAvailable()) return;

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

// ─── HISTORY TABLE (the chart's rates, newest first; same flag) ───────────────

const SILVER_ROWS = 15; // before "Show more"
let silverAllRows = false;

function renderSilverHistory() {
  const section = document.getElementById("section-history");
  if (!section) return;
  section.hidden = !silverOn("silver_history") || !silverHistory;
  if (section.hidden) return;
  const rows = [...silverHistory].reverse();
  const withYear = spansYears(rows.map((r) => Date.parse(r[0])));
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  const change = (d) => (d > 0 ? `<span class="delta-up">↑ ₹${fmtINR(d)}</span>`
    : d < 0 ? `<span class="delta-down">↓ ₹${fmtINR(-d)}</span>` : `<span class="delta-flat">·</span>`);
  document.getElementById("silver-history-body").innerHTML = rows
    .slice(0, silverAllRows ? rows.length : SILVER_ROWS)
    .map(([day, rate], i) => `<tr><td>${fmtDateShort(day, withYear)}</td><td class="num">₹${fmtINR(rate)}</td>` +
      `<td class="num">${rows[i + 1] ? change(rate - rows[i + 1][1]) : `<span class="delta-flat">—</span>`}</td></tr>`)
    .join("");
  const more = document.getElementById("silver-history-more");
  more.hidden = rows.length <= SILVER_ROWS;
  more.textContent = silverAllRows ? t("historyShowLess") : t("historyShowMore", { n: rows.length - SILVER_ROWS });
}

// ─── PAGE ─────────────────────────────────────────────────────────────────────

function renderSilverPage() {
  renderSilver();
  renderSilverCompare();
  renderSilverMovers();
  renderSilverChart();
  renderSilverHistory();
  updateSectionNav(); // the chart and the table may have come or gone
}

// A failed re-fetch keeps what the page already shows.
async function loadSilver() {
  const get = async (flag, url, validate) => (silverOn(flag) ? validate(await loadJSON(url).catch(() => null)) : null);
  const [d, rows, shop, mov] = await Promise.all([
    get("silver_rate", SILVER_URL, silverValidate),
    get("silver_history", SILVER_HISTORY_URL, silverHistoryValidate),
    get("silver_shop_price", SILVER_SHOP_URL, silverShopValidate),
    get("silver_history", SILVER_MOVERS_URL, silverMoversValidate),
  ]);
  silverShop = shop || (silverShop && silverShopValidate(silverShop)) || false;
  silverMovers = mov || (silverMovers && silverMoversValidate(silverMovers)) || false;
  if (d || !silverData) silverData = d || false;
  if (rows || !silverHistory) silverHistory = rows || false;
  const main = document.querySelector("main[data-loading]"); // the first load: show the sections below the rate
  // A link to a section (#silver-pay): sections are about to open above it. Follow it, unless the reader has moved on.
  const target = main && location.hash && document.getElementById(location.hash.slice(1));
  const page = document.documentElement;
  const there = target && (Math.abs(target.getBoundingClientRect().top) < 150
    || window.scrollY + window.innerHeight >= page.scrollHeight - 2);
  main?.removeAttribute("data-loading");
  renderSilverPage();
  if (there) target.scrollIntoView();
}

function applySilverLanguage(lang) {
  setLang(lang);
  applyStaticStrings();
  applyDevanagariFont();
  renderSilverPage();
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
  initSectionNav();
  document.getElementById("silver-history-more")?.addEventListener("click", () => {
    silverAllRows = !silverAllRows;
    renderSilverHistory();
  });
  for (const id of ["silver-grams", "silver-purity", "silver-making", "silver-making-unit"]) {
    document.getElementById(id)?.addEventListener("input", renderSilverCost);
  }
  window.addEventListener("load", renderSilverChart); // by now the chart library has come or failed
  document.addEventListener("themechange", renderSilverChart); // a canvas keeps the colours it was drawn with
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") loadSilver(); });
  renderSilverPage();
  loadSilver();
})();
