// app.js — Buyer-focused gold rate tracker.

// The Sentry bundle is an `async` <script> (index.html), so it can finish loading either before
// or after this file runs. The old code initialised only if it had already loaded, so whenever
// the bundle lost the race (slow network, cold cache) init never ran and every later
// Sentry.captureException was a silent no-op -- even with a valid DSN. (A fast headless-browser
// run had the bundle win, so this is a latent path, not the one measured there.) initSentry() is
// idempotent and is called from both places: right here (bundle came first) and from the
// bundle's onload (bundle came second).
const SENTRY_DSN = "https://2e98b42dc04c8e5335fee33706e5ef6c@o4512123391836160.ingest.de.sentry.io/4512123398062160"; // public by design (a DSN only permits sending events)
let sentryInitialised = false;
function initSentry() {
  if (sentryInitialised || typeof Sentry === "undefined") return;
  sentryInitialised = true;
  Sentry.init({
    dsn: SENTRY_DSN,
    sampleRate: 1.0,        // capture every error event
    tracesSampleRate: 0.0,  // no performance tracing (not needed)
    sendDefaultPii: false,  // no user identifiers; the SDK default, stated so it is visible
    // Only the deployed Pages origin counts as production, so local/preview runs cannot
    // pollute the production issue list.
    environment: location.hostname === "gaurav-gandhi-2411.github.io" ? "production" : "development",
  });
}
window.__onSentryReady = initSentry;
initSentry();

const DATA_URL      = "data/prices.json";
const FORECAST_URL  = "data/forecast.json";
const BACKTEST_URL  = "data/backtest.json";
const DRIFT_URL     = "data/drift_metrics.json";
const METRICS_URL   = "data/metrics_history.json";
const COVERAGE_URL  = "data/coverage_metrics.json";
// GG 4c (2026-09-25): the trend chart's series -- 22K = IBJA x frozen calibration, one row
// per IBJA publishing day (scripts/build_ibja_derived_prices.py --public-out). An estimate,
// never a retailer observation; see chartSeries().
const DERIVED_PRICES_URL = "data/ibja_derived_prices.json";
const LONG_HISTORY_URL   = "data/long_history_monthly.json"; // flag long_history (OFF): monthly samples
const CADENCE_URL   = "data/cadence_metrics.json"; // R2: measured price-check interval (price_checks block), see ml/cadence_metrics.py
// AE1 (audit 2026-09-10): walk-forward MEASURED coverage of the IBJA-calibrated
// tier's actual displayed band, see ml.calibration.save_calibration_band_coverage.
// Previously fetched by nothing -- the on-page confidence claim rendered
// forecast.nominal_coverage (a hardcoded design target) instead, unable to ever
// reflect this file even when it showed the band under-covering. See
// renderStaleBanner()/deriveMeasuredBandCoverage() below.
const CALIBRATION_BAND_COVERAGE_URL = "data/calibration_band_coverage.json";
// page_v2 (item 6, flagged OFF) -- none of these five have a producing pipeline on
// master as of this PR; every fetch below is caught to null on any failure (missing
// file, malformed JSON) and every page_v2 reader treats null/malformed the same as
// "not shipped yet": render nothing for that piece, never guess.
const MARKUP_TODAY_URL = "data/markup_today.json"; // F1 markup_meter -- feat/markup-meter-model, unmerged
const WAIT_OR_BUY_TODAY_URL = "data/wait_or_buy_today.json"; // F2 wait_or_buy -- PR #2020
const EVENT_WATCH_TODAY_URL = "data/event_watch_today.json"; // F4 event_watch, ADR 050
const NEXT_DAY_RANGE_SHADOW_URL = "data/next_day_range_shadow.json"; // job 3, no producing pipeline yet
const WEEKLY_RANGE_SHADOW_LOG_URL = "data/weekly_range_shadow_log.json"; // job 3, scripts/run_weekly_range_shadow.py

// Staleness threshold (hours) shared with Python inference.py _STALE_THRESHOLD_H.
// Per ADR 025 this now gates Tanishq *enrichment* freshness, not primary staleness.
const STALE_THRESHOLD_H = 8;

// R3 (audit 2026-09-04): the ibja_calibrated tier is ADR 025's normal steady
// state -- every scrape cycle that misses the STALE_THRESHOLD_H=8h window
// lands here, which is routine and stays silent about *why* on purpose (see
// the comment at this constant's only call site). But when Tanishq
// confirmation has been silent for a LONG time, not just this cycle, that's
// a different, worth-naming state -- the same "seventh silent fallback" this
// audit already flagged: the page otherwise renders the ibja_calibrated tier
// identically whether Tanishq confirmed 2h ago or 3 weeks ago. Matches
// worker-deadman's own TANISHQ_WARN_HOURS (same false-alarm-budget-derived
// value, see src/deadman.mjs's own comment for the arithmetic) so the page
// and the out-of-band alert agree on what "long" means.
const TIER_DEGRADED_THRESHOLD_H = 48;

// D4: True when running as an installed PWA launched from the home screen.
// navigator.standalone is iOS WebKit's proprietary flag (true/false/undefined).
// matchMedia display-mode:standalone is the W3C standard (patchy on older iOS).
// OR'ing both gives best cross-platform coverage without false positives.
const IS_STANDALONE =
  window.matchMedia("(display-mode: standalone)").matches ||
  window.navigator.standalone === true;

// True on iOS/iPadOS Safari (and any other iOS browser -- all iOS browsers are
// WebKit under the hood, so this applies regardless of what's in the UA string
// beyond the OS itself). Classic UA check plus the iPadOS 13+ case, where an
// iPad reports "MacIntel" like desktop Safari but is touch-capable.
const IS_IOS =
  /iPad|iPhone|iPod/.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

const INSTALL_PROMPT_DISMISSED_KEY = "install-prompt-dismissed";
const FIRST_VISIT_DISMISSED_KEY = "first-visit-dismissed";

const fmtINR = (n) =>
  typeof n === "number"
    ? n.toLocaleString("en-IN", { maximumFractionDigits: 0 })
    : "—";

function rupee(n) {
  if (typeof n !== "number") return "—";
  return `<span class="rupee">₹</span>${fmtINR(n)}`;
}

// English keeps its existing hand-tuned short form ("2h ago") unchanged — only Hindi
// gets a real Intl.RelativeTimeFormat path, which handles Hindi's grammar/pluralization
// correctly via CLDR data (not a word-swap of the English template). numeric:"auto" lets
// it say "अभी-अभी"-equivalent phrasing where natural, but we drive the actual "just now"
// case ourselves for consistency with the English branch's own explicit just-now case.
function fmtRelative(iso) {
  const d    = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (currentLang === "hi") {
    if (diff < 60) return t("relJustNow");
    const rtf = new Intl.RelativeTimeFormat("hi-IN", { numeric: "auto", style: "long" });
    if (diff < 3600)  return rtf.format(-Math.round(diff / 60), "minute");
    if (diff < 86400) return rtf.format(-Math.round(diff / 3600), "hour");
    return rtf.format(-Math.round(diff / 86400), "day");
  }
  if (diff < 60)    return t("relJustNow");
  if (diff < 3600)  return t("relMinAgo", { n: Math.round(diff / 60) });
  if (diff < 86400) return t("relHoursAgo", { n: Math.round(diff / 3600) });
  return t("relDaysAgo", { n: Math.round(diff / 86400) });
}

// Retailer takedown (ADR 059, docs/RETAILER_TAKEDOWN.md): when a retailer is taken
// down, prices.json is rebuilt from IBJA x calibration by
// scripts/build_ibja_derived_prices.py and every row carries this source tag. Such a
// row is NOT a Tanishq observation, so nothing that names Tanishq may be rendered
// from it (hero location line, "Tanishq last confirmed", the long-silent banner
// clause, the calculator's "Tanishq store rate"). Inert today: no live row has it.
const DERIVED_SOURCE_PREFIX = "ibja_calibrated";
function isDerivedReading(r) {
  return !!r && typeof r.source === "string" && r.source.startsWith(DERIVED_SOURCE_PREFIX);
}

// E2 (GG decision, 2026-09-25) + ADR 059 display gates. The hero names Tanishq only for a
// real Tanishq reading, and only one that passes both gates below; every other figure it
// shows is labelled as our estimate. Both constants mirror ml/inference.py (never a second,
// drifting definition): TANISHQ_IBJA_MAX_DEVIATION = _TANISHQ_IBJA_MAX_DEVIATION (a
// Tanishq figure >12% from the IBJA-based estimate is a suspected mis-read, not shown as
// Tanishq's rate) and RETAILER_READING_MAX_AGE_H = _FUSION_MAX_AGE_H (a retailer-named
// figure older than 36h is not shown). "Fresh" is STALE_THRESHOLD_H (ADR 025), unchanged.
const TANISHQ_IBJA_MAX_DEVIATION = 0.12;
const RETAILER_READING_MAX_AGE_H = 36;

// "10:40 AM today" / "10:40 AM yesterday" / "10:40 AM, 21 Sept", IST, in the active language.
function fmtCheckedWhen(iso, nowMs = Date.now()) {
  const d = new Date(iso);
  const time = new Intl.DateTimeFormat(currentLang === "hi" ? "hi-IN" : "en-US", {
    timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit", hour12: true, numberingSystem: "latn",
  }).format(d);
  const day = istDayKey(d);
  if (day === istDayKey(new Date(nowMs))) return t("whenToday", { time });
  if (day === istDayKey(new Date(nowMs - 86_400_000))) return t("whenYesterday", { time });
  return t("whenOnDate", { time, date: fmtDateShort(iso) });
}

// Decides what the hero shows. Pure: readings = prices.json rows, forecast = forecast.json.
// kind:
//   "tanishq_live"      a real Tanishq reading, <= STALE_THRESHOLD_H old, plausible -> shown
//                       as Tanishq's listed rate with its check time.
//   "estimate"          our IBJA-based (or other-jewellers) estimate, labelled as ours;
//                       tanishqLine optionally cites the last plausible Tanishq reading
//                       WITH its figure and its date and time (GG decision 4b, 2026-09-25:
//                       never a date alone). Past RETAILER_READING_MAX_AGE_H the wording
//                       changes to say it has not updated since; the figure stays.
//   "tanishq_last_only" no estimate exists this cycle (inference tier 4): the last Tanishq
//                       reading, labelled "last checked" with its date and time.
//   "empty"             nothing to show (the renderer keeps its existing "—" path).
// A Tanishq takedown (IBJA-derived prices.json rows, ADR 059) never yields a Tanishq kind
// or line: the rows are not Tanishq observations.
// showChange (GG 4b/4c): "today's change" is Tanishq-vs-previous-Tanishq only, and only
// when the hero figure IS that latest Tanishq row. Never next to an estimate: mixing a
// Tanishq reading with the IBJA-based series produced false "+Rs.24" moves (E1 preview).
function heroDisplayState(readings, forecast, nowMs = Date.now()) {
  const latest = readings.length ? readings[readings.length - 1] : null;
  const derived = isDerivedReading(latest);
  const estimate = forecast
    && (forecast.price_source === "ibja_calibrated" || forecast.price_source === "fusion_consensus")
    && typeof forecast.current_22k === "number"
    ? { value: forecast.current_22k, source: forecast.price_source }
    : null;
  const raw = latest && !derived && typeof latest["22k"] === "number" ? latest : null;
  // Plausibility reference: the IBJA-based estimate when this cycle has one (ADR 059's
  // gate exactly). On inference tier 1/4 forecast.current_22k is the Tanishq value that
  // inference itself already gated against IBJA, so a newer reading is checked against it.
  const ref = estimate ? estimate.value
    : (forecast && typeof forecast.current_22k === "number" ? forecast.current_22k : null);
  const passes = (v) => ref == null || Math.abs(v - ref) / ref <= TANISHQ_IBJA_MAX_DEVIATION;
  // The Tanishq reading the hero may cite: the latest row if it passes the gate; failing
  // that, on a Tanishq tier, the value inference gated at forecast.scraped_at; else none.
  let tanishq = null;
  if (raw && passes(raw["22k"])) {
    tanishq = raw;
  } else if (raw && !estimate && forecast && forecast.price_source === "tanishq_scrape"
             && forecast.scraped_at && typeof forecast.current_22k === "number") {
    tanishq = { "22k": forecast.current_22k, timestamp: forecast.scraped_at };
  }
  const ageH = tanishq ? (nowMs - new Date(tanishq.timestamp).getTime()) / 3_600_000 : Infinity;

  if (tanishq && ageH <= STALE_THRESHOLD_H) {
    return { kind: "tanishq_live", price: tanishq["22k"], approx: false,
      labelKey: "heroLabelTanishqLive", labelParams: { when: fmtCheckedWhen(tanishq.timestamp, nowMs) },
      tanishqLine: null, showChange: tanishq === raw };
  }
  if (estimate) {
    let tanishqLine = null;
    if (tanishq) {
      const params = { when: fmtCheckedWhen(tanishq.timestamp, nowMs), price: fmtINR(tanishq["22k"]) };
      tanishqLine = { key: ageH <= RETAILER_READING_MAX_AGE_H ? "heroTanishqLastRate" : "heroTanishqOldRate", params };
    }
    return { kind: "estimate", price: estimate.value, approx: true,
      labelKey: estimate.source === "fusion_consensus" ? "heroLabelEstimateFusion" : "heroLabelEstimateIbja",
      labelParams: {}, tanishqLine, showChange: false };
  }
  if (tanishq) {
    return { kind: "tanishq_last_only", price: tanishq["22k"], approx: false,
      labelKey: "heroLabelTanishqLastChecked", labelParams: { when: fmtCheckedWhen(tanishq.timestamp, nowMs) },
      tanishqLine: null, showChange: tanishq === raw };
  }
  if (derived && typeof latest["22k"] === "number") {
    return { kind: "estimate", price: latest["22k"], approx: true,
      labelKey: "heroLabelEstimateIbja", labelParams: {}, tanishqLine: null, showChange: false };
  }
  return { kind: "empty", price: null, approx: false, labelKey: null, labelParams: {}, tanishqLine: null, showChange: false };
}

// Human-readable label for tier-3 fusion_sources (e.g. ["grt","malabar"] -> "GRT, Malabar").
// Never crashes on a missing/null sources list — falls back to a generic label.
function fusionSourcesLabel(sources) {
  const NAMES = { grt: t("fusionSourceGrt"), malabar: t("fusionSourceMalabar") };
  const labels = (sources || []).map(s => NAMES[s] || s);
  return labels.length ? labels.join(", ") : t("fusionSourceFallback");
}

// One reading per IST calendar day (latest timestamp wins).
// Used in display/chart paths AND in the daily-average computations (vs-7d/vs-30d avg,
// verdict avg30d). allReadings stays raw for everything else: conformal PI, backtest
// inputs, trend slope, current price — those must not be time-averaged away.
function dedupeByISTDay(readings) {
  const byDay = new Map();
  for (const r of readings) {
    const key = new Date(r.timestamp).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" });
    byDay.set(key, r);
  }
  return [...byDay.values()];
}

// ─── DISPLAY-ONLY DEDUP (Φ8C' / absorbed from Ψ3C.3) ────────────────────────
// prices.json is NEVER modified. ML pipeline reads it directly.

function dedupReadings(readings) {
  if (readings.length === 0) return [];
  const groups = [];
  let g = { reading: readings[0], endTimestamp: readings[0].timestamp, count: 1 };
  for (let i = 1; i < readings.length; i++) {
    if (readings[i]["22k"] === g.reading["22k"]) {
      g.endTimestamp = readings[i].timestamp;
      g.count++;
    } else {
      groups.push(g);
      g = { reading: readings[i], endTimestamp: readings[i].timestamp, count: 1 };
    }
  }
  groups.push(g);
  return groups;
}

// withYear (GG P0 2026-11-05): any list of dates that spans two calendar years must say which
// year each date is in -- "19 Jan, 13 Sept, 17 Jul" on a multi-year chart read as one year.
function fmtDateShort(iso, withYear = false) {
  const locale = currentLang === "hi" ? "hi-IN" : "en-IN";
  return new Intl.DateTimeFormat(locale, {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", numberingSystem: "latn",
    ...(withYear ? { year: "numeric" } : {}),
  }).format(new Date(iso));
}

// True when the timestamps (ISO strings or ms) fall in more than one IST calendar year. Pure.
function spansYears(times) {
  const years = new Set(times.map((x) =>
    new Date(x).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }).slice(0, 4)));
  return years.size > 1;
}

// Trend-chart x-axis tick (GG P0 2026-11-05): the axis is time-proportional, so a tick is a ms
// value, not a row. The year is shown whenever the plotted points span two calendar years.
function chartTickLabel(ms, withYear) {
  return fmtDateShort(new Date(ms).toISOString(), withYear);
}
// Points further apart than this are not joined by the line: a straight segment across a gap
// reads as a price path nobody observed. IBJA's longest normal break is a 4-day holiday weekend.
const CHART_MAX_JOIN_MS = 7 * 86_400_000;

let chart            = null;
let allReadings      = [];
let currentRange     = "30";   // tracks active chart tab for refreshData()
let pwaHelpDismissed = false; // D5: set true when user taps ✕; survives re-renders
let chartPinnedIndex  = null;  // index of tapped chart point; null = no callout
let derivedSeries     = null;  // data/ibja_derived_prices.json rows (GG 4c); null until loaded
let longHistory       = null;  // data/long_history_monthly.json (only fetched when flag long_history is on)
let chartIsEstimate   = false; // what the chart currently plots (drives the ≈ in its callout)
let trackRecordChart  = null;  // Chart.js instance for forecast-vs-actual section
let displayedPrice    = null;  // Φ16-4: last rendered hero price; drives number tick
let shareState        = null;  // what the hero shows, for a shared message (null: nothing to share)

// Pure (brief item 3d, 2026-12-20): the text a shared message carries. Only what the hero itself
// shows, in the page's language: the figure, its source/time line, the change chip, the date, and
// the link. Never the verdict or anything that reads as advice. Every phrase is an existing,
// already-reviewed page string, so no new wording (or Hindi) is introduced here.
function shareMessage({ eyebrow, date, price, approx, sourceLine, changeLine, url }) {
  const lines = [];
  if (typeof price === "number" && Number.isFinite(price) && price > 0) {
    // date is null for an old reading: its source line already says when it was checked, and
    // stamping today's date on it would overstate how fresh it is.
    lines.push(`${eyebrow}${date ? ` · ${date}` : ""}: ${approx ? "≈ " : ""}₹${fmtINR(price)}`);
    if (sourceLine) lines.push(sourceLine);
    if (changeLine) lines.push(changeLine);
  }
  if (url) lines.push(url);
  return lines.join("\n");
}

// Pure: WhatsApp's documented click-to-chat share link (no SDK, no account, nothing stored).
function whatsappHref(text) {
  return "https://wa.me/?text=" + encodeURIComponent(text);
}
let _heroTickRaf      = null;  // Φ16-4: RAF handle; cancelled when a new tick starts
let lastForecast      = null;  // Φ16-2: stored for stale-banner re-evaluation on online restore
let lastBacktest      = null;  // cached so applyLanguage() can re-render methodology/track-record without re-fetching
let lastDrift         = null;
let lastCoverage      = null;
let lastCadenceMetric = null; // R2: cached so applyLanguage() can re-render the cadence claim without re-fetching
// AE1 (audit 2026-09-10): cached so applyLanguage()/reconnect can re-render the
// calibration confidence clause without re-fetching. This is the WALK-FORWARD
// MEASURED coverage of the band actually shown, data/calibration_band_coverage.json.
let lastBandCoverage  = null;
// page_v2 (item 6, flagged OFF) -- cached for symmetry with the vars above, even though
// nothing currently re-renders page_v2 after its one call at the end of init() (see
// renderFlaggedFeatures()'s own comment for why applyLanguage() does not need to).
let lastMarkupToday          = null;
let lastWaitOrBuy            = null;
let lastEventWatch           = null;
let lastNextDayRangeShadow   = null;
let lastWeeklyRangeShadowLog = null;

// Ψ3C.2: stagger card-enter animation across a list of elements.
// Forces a reflow between remove/add so the animation restarts each time.
function staggerEnter(elements, step = 30) {
  elements.forEach((el, i) => {
    if (!el) return;
    el.classList.remove("card-enter");
    void el.offsetWidth; // reflow triggers animation restart
    el.style.animationDelay = `${i * step}ms`;
    el.classList.add("card-enter");
  });
}

// Φ16-4: count/tick hero price from old value to new (~400ms ease-out cubic).
// JS-driven — must gate on matchMedia explicitly; the global CSS override won't suppress a JS counter.
function animateNumberTick(el, fromVal, toVal, durationMs = 400) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    el.innerHTML = rupee(toVal);
    return;
  }
  if (_heroTickRaf) { cancelAnimationFrame(_heroTickRaf); _heroTickRaf = null; }
  const start = performance.now();
  const step = (now) => {
    const t      = Math.min((now - start) / durationMs, 1);
    const eased  = 1 - Math.pow(1 - t, 3); // ease-out cubic
    el.innerHTML = rupee(Math.round(fromVal + (toVal - fromVal) * eased));
    if (t < 1) {
      _heroTickRaf = requestAnimationFrame(step);
    } else {
      _heroTickRaf = null;
      el.innerHTML = rupee(toVal); // snap to exact final value
    }
  };
  _heroTickRaf = requestAnimationFrame(step);
}

// No fetch here ever waited on another fetch's result — only render ordering did — but
// with no timeout a single stalled connection could still hang a section on its "Loading…"
// placeholder indefinitely. LOAD_TIMEOUT_MS bounds every fetch so a stall degrades to an
// honest error within a fixed budget instead of hanging forever (render-smoke incident).
const LOAD_TIMEOUT_MS = 10_000;

async function loadJSON(url, timeoutMs = LOAD_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${url}?t=${Date.now()}`, { signal: controller.signal });
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    return await res.json();
  } catch (err) {
    if (err.name === "AbortError") throw new Error(`Timed out after ${timeoutMs}ms loading ${url}`);
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

async function load() {
  const data = await loadJSON(DATA_URL);
  data.sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
  return data;
}

// ─── VERDICT ──────────────────────────────────────────────────────────────────

/**
 * Compute a buyer-facing verdict from price history and forecast.
 * Returns { type, headline, reason, icon } where type is:
 *   "down"    — prices falling, no rush
 *   "up"      — prices rising, consider acting sooner
 *   "flat"    — no strong signal
 *   "unknown" — insufficient data
 *
 * THREE-BUCKET RULES (deterministic):
 *
 * TRENDING_DOWN → "Trending down this week"
 *   Condition: 7-day slope < −₹100
 *              AND (forecast below current  OR  current below 30d avg)
 *   Why two signals: a single 7-day slope can be noisy (festival spikes,
 *   weekend data gaps). A confirming signal from forecast or 30d mean
 *   reduces false alarms.
 *
 * TRENDING_UP → "Trending up this week"
 *   Condition: 7-day slope > +₹100
 *              AND (forecast above current  OR  current above 30d avg)
 *
 * FLAT → "Roughly flat this week"  (DEFAULT)
 *   Condition: slope within ±₹100, OR the two signals conflict.
 */
// The latest reading dated (IST) on or before the newest reading's IST date minus 7 days: "a week
// ago" for a week-over-week move, whatever the time of day. null if the history is shorter. Pure.
function weekAgoReading(prices) {
  if (!prices || prices.length < 2) return null;
  const istDate = (iso) =>
    new Date(new Date(iso).getTime() + 5.5 * 3600e3).toISOString().slice(0, 10);
  const last = new Date(istDate(prices[prices.length - 1].timestamp) + "T00:00:00Z");
  const target = new Date(last.getTime() - 7 * 86_400_000).toISOString().slice(0, 10);
  let ref = null;
  for (const p of prices) {
    if (istDate(p.timestamp) <= target) ref = p;
    else break;
  }
  return ref;
}

function computeVerdict(prices, forecast) {
  const SLOPE_THRESHOLD = 100; // ₹ change over 7 days to count as a trend

  if (!prices || prices.length < 2) {
    return {
      type: "unknown",
      icon: "○",
      headline: t("verdictHeadlineUnknown"),
      reason: t("verdictReasonUnknown"),
    };
  }

  const now     = Date.now();
  const current = prices[prices.length - 1]["22k"];

  // 7-day move: current vs the price a calendar week earlier (weekAgoReading). Before
  // 2026-11-06 this was the oldest reading inside a rolling 168 h window from now; on the daily
  // estimate series (rows at 17:00 IST) that window had already dropped last week's row every
  // evening, so "this week" measured 6 days (+Rs.379 shown vs +Rs.175 real on 5 Nov 2026).
  const ms7d    = 7 * 24 * 3600 * 1000;
  const within7d = prices.filter(p => now - new Date(p.timestamp).getTime() <= ms7d);
  const ref7d    = weekAgoReading(prices)
    ?? (within7d.length > 1 ? within7d[0] : prices[Math.max(0, prices.length - 5)]);
  const slope7d  = current - ref7d["22k"];

  // 30-day average over IST-day-deduped daily series — one reading per day, latest wins.
  // Deduped so "30-day average" means the avg of 30 daily prices, not time-weighted over ~8
  // readings/day (a flat-held price would otherwise dominate the average).
  const within30d = prices.filter(p => now - new Date(p.timestamp).getTime() <= 30 * 24 * 3600 * 1000);
  const daily30d  = dedupeByISTDay(within30d);
  const avg30d    = daily30d.length > 0
    ? Math.round(daily30d.reduce((s, p) => s + p["22k"], 0) / daily30d.length)
    : current;
  const vsAvg30d  = current - avg30d;

  // Forecast direction (0 if unavailable).
  const forecastDelta = (forecast && typeof forecast.predicted_22k === "number")
    ? forecast.predicted_22k - current
    : 0;

  // ── Classify ──
  if (slope7d < -SLOPE_THRESHOLD && (forecastDelta < 0 || vsAvg30d < 0)) {
    const absDelta = fmtINR(Math.abs(Math.round(slope7d)));
    const avgDelta = vsAvg30d < 0 ? fmtINR(Math.abs(vsAvg30d)) : null;
    return {
      type: "down",
      icon: "↓",
      headline: t("verdictHeadlineDown"),
      reason: t("verdictReasonDown", { delta: absDelta, avgDelta }),
    };
  }

  if (slope7d > SLOPE_THRESHOLD && (forecastDelta > 0 || vsAvg30d > 0)) {
    const delta    = fmtINR(Math.round(slope7d));
    const avgDelta = vsAvg30d > 0 ? fmtINR(Math.abs(vsAvg30d)) : null;
    return {
      type: "up",
      icon: "↑",
      headline: t("verdictHeadlineUp"),
      reason: t("verdictReasonUp", { delta, avgDelta }),
    };
  }

  // Flat — describe magnitude of stability.
  const absSlope = Math.abs(Math.round(slope7d));
  const dirWordKey = slope7d > 0 ? "dirWordUp" : slope7d < 0 ? "dirWordDown" : "dirWordUnchanged";
  const flatReason = absSlope < 20
    ? t("verdictReasonFlatBarely")
    : t("verdictReasonFlatMoved", { dirWord: t(dirWordKey), amount: fmtINR(absSlope) });
  return {
    type: "flat",
    icon: "→",
    headline: t("verdictHeadlineFlat"),
    reason: flatReason,
    weekText: absSlope < 20
      ? t("weekTextBarely")
      : t("weekTextMoved", { dirWord: t(dirWordKey), amount: fmtINR(absSlope) }),
  };
}

// A flat week next to a large move today must not read as "steady": the hero shows the day's move
// (Tanishq rows), the verdict describes the week (our estimate series), and 2026-12-05 showed
// "+Rs.445 today" above "Steady this week". When the verdict is flat and the shop rate moved by
// at least the verdict's own trend threshold (Rs.100) today, say both. Pure; other verdicts pass
// through unchanged. dayDelta is computeTodayChange().delta, or null when no change is shown.
// The measured live record of the shown range: how many days it was issued live and on how many the
// real rate stayed inside (forecast.json next_fix.demotion.live_monitor, written by ml.live_monitor).
// Pure. null (claim dropped) below the monitor's own first look of 10 live days or on any odd shape.
const LIVE_RANGE_MIN_DAYS = 10;
function liveRangeRecord(nf) {
  // ADR 083: while the hourly model sets the range (next_fix.hourly_live.live), the record quoted is
  // that model's own, never P3's; the keys are the same ones ml/hourly_live.py publishes.
  const lm = nf?.hourly_live?.live === true ? nf.hourly_live : nf?.demotion?.live_monitor;
  if (!lm || lm.checked !== true) return null;
  const n = lm.coverage_n_live;
  const c = lm.coverage_live;
  if (!Number.isInteger(n) || n < LIVE_RANGE_MIN_DAYS) return null;
  if (typeof c !== "number" || !Number.isFinite(c) || c < 0 || c > 1) return null;
  return { k: Math.round(c * n), n };
}

const DAY_MOVE_NOTE_MIN = 100; // the same Rs.100 computeVerdict uses for "a trend"
function adjustFlatForDayMove(verdict, dayDelta) {
  if (!verdict || verdict.type !== "flat" || typeof verdict.weekText !== "string") return verdict;
  if (typeof dayDelta !== "number" || !Number.isFinite(dayDelta)) return verdict;
  if (Math.abs(dayDelta) < DAY_MOVE_NOTE_MIN) return verdict;
  return {
    ...verdict,
    headline: t("verdictHeadlineFlatDayMove"),
    reason: t("verdictReasonFlatDayMove", {
      weekText: verdict.weekText,
      dayWord: t(dayDelta > 0 ? "dayWordUp" : "dayWordDown"),
      amount: fmtINR(Math.abs(Math.round(dayDelta))),
    }),
  };
}

// ─── TODAY'S CHANGE ────────────────────────────────────────────────────────────

// Returns { delta, basis } or null. `basis` is "today" when the change is measured
// against an earlier reading from the SAME IST day, or "since last" when it falls
// back to the previous reading (which — given scrape gaps — may be from yesterday).
// The UI labels the change accordingly so we never call a yesterday-to-now move "today".
function computeTodayChange(readings) {
  if (readings.length < 2) return null;
  const latest   = readings[readings.length - 1];
  const istDay   = (iso) =>
    new Date(iso).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" });
  const todayKey = istDay(latest.timestamp);

  // Walk backward to find the index of the earliest reading of today (IST).
  let earliestTodayIdx = -1;
  for (let i = readings.length - 1; i >= 0; i--) {
    if (istDay(readings[i].timestamp) === todayKey) {
      earliestTodayIdx = i;
    } else {
      break;
    }
  }

  const earliestToday = earliestTodayIdx >= 0 ? readings[earliestTodayIdx] : null;
  const sinceLast = {
    delta: latest["22k"] - readings[readings.length - 2]["22k"],
    basis: "since last",
  };

  // If today has only one reading or we couldn't find an earlier one, use readings[-2].
  if (!earliestToday || earliestToday === latest) {
    return sinceLast;
  }

  // Sanity guard: if today's first reading differs from the reading immediately before
  // it (yesterday's close) by more than 3%, treat it as a potential scraper anomaly —
  // a bad opening reading would make "today's change" wildly misleading. Fall back to
  // comparing latest against readings[-2] (the reading right before latest), which is
  // recent and not subject to the same day-boundary artifact.
  if (earliestTodayIdx > 0) {
    const prevClose = readings[earliestTodayIdx - 1];
    const pctChange = Math.abs(earliestToday["22k"] - prevClose["22k"]) / prevClose["22k"];
    if (pctChange > 0.03) {
      return sinceLast;
    }
  }

  return { delta: latest["22k"] - earliestToday["22k"], basis: "today" };
}

// ─── COMPARISON CARD VALUES ───────────────────────────────────────────────────

function computeComparisons(readings) {
  if (readings.length === 0) return null;
  const now     = Date.now();
  const current = readings[readings.length - 1]["22k"];
  const avg     = (arr) => Math.round(arr.reduce((s, v) => s + v, 0) / arr.length);
  const p22     = (r) => r["22k"];

  // raw7d/raw30d stay raw so vsLow reflects the actual extreme price reached during the period.
  // prices7d/prices30d are deduped to one reading per IST day so vs-7d/vs-30d avg = avg of daily
  // prices, not time-weighted over ~8 readings/day (a flat-held price repeats ~8×/day and
  // would otherwise dominate the average — see dedupeByISTDay() comment for scope of this rule).
  const raw7d    = readings.filter(r => now - new Date(r.timestamp).getTime() <= 7 * 86400e3);
  const raw30d   = readings.filter(r => now - new Date(r.timestamp).getTime() <= 30 * 86400e3);
  const prices7d  = dedupeByISTDay(raw7d).map(p22);
  const prices30d = dedupeByISTDay(raw30d).map(p22);
  const spanDays  = Math.round((now - new Date(readings[0].timestamp).getTime()) / 86400e3);

  return {
    vs7d:     prices7d.length  > 1 ? current - avg(prices7d)          : null,
    vs30d:    prices30d.length > 1 ? current - avg(prices30d)         : null,
    vsLow:    raw30d.length    > 0 ? current - Math.min(...raw30d.map(p22)) : null,
    spanDays,
  };
}

// ─── GOOD-PRICE SIGNALS ───────────────────────────────────────────────────────
// Computes the two 30-day signals for "Is today a good price?":
//   percentile30d — % of IST-day-deduped daily prices in the last 30 days that
//                   are at/below today's price (distribution-aware position)
//   vsAvg30d      — today's price minus the mean of those 30 daily prices
//
// Returns null when fewer than 5 distinct IST days are available in the 30d window
// (not enough data for a meaningful signal).
// The "90-day band position" signal is deferred until ~90 distinct days accumulate
// (currently 48 days); see Decision Log Φ11-2 band-at-90d revisit trigger.

function computeGoodPriceSignals(readings) {
  if (!readings || readings.length < 2) return null;

  const now     = Date.now();
  const current = readings[readings.length - 1]["22k"];

  const within30d = readings.filter(
    r => now - new Date(r.timestamp).getTime() <= 30 * 86400e3,
  );
  const daily30d  = dedupeByISTDay(within30d);
  const nDays30d  = daily30d.length;
  if (nDays30d < 5) return null;

  const prices30d     = daily30d.map(r => r["22k"]);
  const percentile30d = Math.round(
    prices30d.filter(p => p <= current).length / nDays30d * 100,
  );

  const avg30d   = Math.round(prices30d.reduce((s, p) => s + p, 0) / nDays30d);
  const vsAvg30d = current - avg30d;

  // Four-tier verdict (Φ18A)
  let verdictLead, verdictType, supportLine1;
  if (percentile30d <= 20) {
    verdictType  = "cheap";
    verdictLead  = t("verdictLeadCheap");
    supportLine1 = t("supportLine1Cheap");
  } else if (percentile30d <= 40) {
    verdictType  = "below-mid";
    verdictLead  = t("verdictLeadBelowMid");
    supportLine1 = t("supportLine1BelowMid");
  } else if (percentile30d <= 70) {
    verdictType  = "mid";
    verdictLead  = t("verdictLeadMid");
    supportLine1 = t("supportLine1Mid");
  } else {
    verdictType  = "high";
    verdictLead  = t("verdictLeadHigh");
    supportLine1 = t("supportLine1High");
  }

  // Unified proof line — consistent frame (cheaper-than / pricier-than), phrased as an
  // actual day count (not a percentage) since a count of real days reads more concretely
  // than an abstract "83%" to a non-technical buyer. Counted directly from prices30d
  // rather than back-derived from the rounded percentile30d, so this never mismatches
  // percentile30d's own rounding.
  const daysCheaperThanToday = prices30d.filter(p => p > current).length;
  const daysPricierThanToday = prices30d.filter(p => p < current).length;
  const proofLine = percentile30d <= 50
    ? t("proofLineCheaper", { days: daysCheaperThanToday, total: nDays30d })
    : t("proofLinePricier", { days: daysPricierThanToday, total: nDays30d });

  // Data-sufficiency degrade note (norm #5) — shown when < 30 distinct days
  const dataSuffNote = nDays30d < 30
    ? t("dataSuffNote", { n: nDays30d })
    : null;

  const absVsAvg = fmtINR(Math.abs(vsAvg30d));
  const supportLine2 = vsAvg30d < 0
    ? t("supportLine2Below", { amount: absVsAvg })
    : vsAvg30d > 0
      ? t("supportLine2Above", { amount: absVsAvg })
      : t("supportLine2At");

  // Divergence: percentile says cheap/low but vs-avg says above average, or vice versa.
  const divergenceNote =
    (percentile30d <= 40 && vsAvg30d > 0) ||
    (percentile30d >= 70 && vsAvg30d < 0)
      ? t("divergenceNote")
      : null;

  return { percentile30d, vsAvg30d, avg30d, nDays30d, verdictLead, verdictType, proofLine, dataSuffNote, supportLine1, supportLine2, divergenceNote };
}

// ─── 90-DAY BAND POSITION (Φ11-2 revisit trigger) ─────────────────────────────
// Deferred at Φ11-2 pending ~90 distinct IST days (48 at the time — too much overlap
// with the 30-day window to be an independent read). That threshold is met as of
// 2026-07-17. This is a SUPPORTING line only — it never changes the 30-day verdict
// hierarchy above (verdictLead/verdictType/proofLine) — and always names its own
// 90-day window + day count so it can't be mistaken for the 30-day read.
//
// Returns null below MIN_DAYS_90D (not enough history for a 90-day comparison to be
// meaningfully different from the 30-day one). Below FULL_DAYS_90D, appends an
// honest data-sufficiency caveat inline rather than hiding the line — same
// graceful-degrade pattern as the 30-day dataSuffNote above.
const MIN_DAYS_90D = 60;
const FULL_DAYS_90D = 90;

function computeBandPos90d(readings) {
  if (!readings || readings.length < 2) return null;

  const now     = Date.now();
  const current = readings[readings.length - 1]["22k"];

  const within90d = readings.filter(
    r => now - new Date(r.timestamp).getTime() <= 90 * 86400e3,
  );
  const daily90d = dedupeByISTDay(within90d);
  const nDays90d = daily90d.length;
  if (nDays90d < MIN_DAYS_90D) return null;

  const prices90d      = daily90d.map(r => r["22k"]);
  const percentile90d  = Math.round(
    prices90d.filter(p => p <= current).length / nDays90d * 100,
  );

  let note = percentile90d <= 50
    ? t("band90dCheaper", { pct: 100 - percentile90d, n: nDays90d })
    : t("band90dMoreExpensive", { pct: percentile90d, n: nDays90d });
  if (nDays90d < FULL_DAYS_90D) {
    note += t("band90dSuffAppend", { n: nDays90d });
  }

  return { percentile90d, nDays90d, note };
}

// ─── 30-DAY TREND RESIDUAL (audit finding, 2026-07-18) ────────────────────────
// The 30-day percentile above is a pure range position — it cannot tell "cheap
// and still falling" from "cheap and stabilizing". Confirmed on the 2026-06
// selloff: percentile30d read "cheap" (3-20) for ~15 straight sessions
// (2026-06-10 to 06-25) while the price kept dropping, falsified the next day
// every time. This fits a Theil-Sen (median-of-pairwise-slopes) line over the
// same 30-day window — robust to the odd promotional-price outlier, unlike
// OLS — and reports today's price as a robust z-score residual off that line:
// strongly negative means today is still falling away from its own recent
// trend; near zero or positive means the price has leveled off or turned back
// toward/above it.
//
// A SUPPORTING line only, mirroring computeBandPos90d: self-labeling, gracefully
// degrades to null on thin data, and never changes the verdict hierarchy
// (verdictLead/verdictType/proofLine) in computeGoodPriceSignals. Descriptive,
// not predictive — it describes where today sits relative to the recent trend,
// it does not forecast tomorrow's move.
//
// Returns null below MIN_DAYS_TREND (Theil-Sen needs enough points for the
// median-of-slopes and residual-MAD estimates to be stable, not noise).
const MIN_DAYS_TREND = 10;
const FLAT_SLOPE_INR_PER_DAY = 5; // |slope| below this reads as "flattened out"
const CHEAP_PERCENTILE_MAX = 40;  // matches computeGoodPriceSignals' below-mid cutoff
const STILL_FALLING_Z = -1;       // residZ below this reads as "not yet stabilized"

function theilSenFit(points) {
  // points: [{x, y}]. Median of all pairwise slopes, then median residual as
  // the intercept — the standard robust (Theil-Sen) line fit.
  const slopes = [];
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const dx = points[j].x - points[i].x;
      if (dx !== 0) slopes.push((points[j].y - points[i].y) / dx);
    }
  }
  slopes.sort((a, b) => a - b);
  const midS = Math.floor(slopes.length / 2);
  const slope = slopes.length % 2 !== 0
    ? slopes[midS]
    : (slopes[midS - 1] + slopes[midS]) / 2;

  const intercepts = points.map(p => p.y - slope * p.x).sort((a, b) => a - b);
  const midI = Math.floor(intercepts.length / 2);
  const intercept = intercepts.length % 2 !== 0
    ? intercepts[midI]
    : (intercepts[midI - 1] + intercepts[midI]) / 2;

  return { slope, intercept };
}

function computeTrendResidual30d(readings, percentile30d) {
  if (!readings || readings.length < 2) return null;

  const now = Date.now();
  const within30d = readings.filter(
    r => now - new Date(r.timestamp).getTime() <= 30 * 86400e3,
  );
  const daily30d = dedupeByISTDay(within30d);
  const nDays = daily30d.length;
  if (nDays < MIN_DAYS_TREND) return null;

  const points = daily30d.map((r, i) => ({ x: i, y: r["22k"] }));
  const { slope, intercept } = theilSenFit(points);

  const absResiduals = points
    .map(p => Math.abs(p.y - (slope * p.x + intercept)))
    .sort((a, b) => a - b);
  const midR = Math.floor(absResiduals.length / 2);
  const mad = absResiduals.length % 2 !== 0
    ? absResiduals[midR]
    : (absResiduals[midR - 1] + absResiduals[midR]) / 2;
  const robustStd = 1.4826 * mad; // normal-consistent scale of the MAD

  const todayIdx = points.length - 1;
  const trendValue = slope * todayIdx + intercept;
  const residual = points[todayIdx].y - trendValue;
  const residZ = robustStd > 0 ? residual / robustStd : 0;

  let trendState;
  if (slope <= -FLAT_SLOPE_INR_PER_DAY) trendState = "falling";
  else if (slope >= FLAT_SLOPE_INR_PER_DAY) trendState = "rising";
  else trendState = "flat";

  const isCheap = typeof percentile30d === "number" && percentile30d <= CHEAP_PERCENTILE_MAX;
  const slopeAbs = fmtINR(Math.round(Math.abs(slope)));

  let note;
  if (isCheap && residZ < STILL_FALLING_Z) {
    note = t("trendCheapStillFalling", { slope: slopeAbs });
  } else if (isCheap) {
    note = t("trendCheapSteadying");
  } else if (trendState === "falling") {
    note = t("trendFalling", { slope: slopeAbs });
  } else if (trendState === "rising") {
    note = t("trendRising", { slope: slopeAbs });
  } else {
    note = t("trendFlat");
  }

  return { slope, residual, residZ, trendState, nDays, note };
}

// ─── DISTANCE TO 90-DAY SUPPORT (audit finding, 2026-07-18) ───────────────────
// The trend-residual line above measures deviation from the recent 30-day slope —
// it cannot distinguish "falling away from trend but still mid-range" from
// "falling away from trend AND sitting on the actual 90-day floor". Confirmed on
// real history: 2026-05-28 (residZ -2.71, price 4.6% above its 90-day low) and
// 2026-06-19 (residZ -2.13, price 0.15% above its 90-day low) carry near-identical
// trend-residual readings but describe different situations — one mid-range and
// falling, the other testing its own floor. Correlation between residZ and this
// distance across the real prices.json history: r≈0.48 (90-day window) —
// moderate, not redundant (scoped 2026-07-18 before building).
//
// Support here is descriptive, not predictive: the plain trailing-90-day low, no
// smoothing or local-minima detection — the simplest construction that stays
// stable day to day and reads as one sentence ("N% above its 3-month low"). A
// SUPPORTING line only, mirroring computeBandPos90d: self-labeling, gracefully
// degrades to null on thin data, never changes the verdict hierarchy
// (verdictLead/verdictType/proofLine) in computeGoodPriceSignals.
//
// Returns null below MIN_DAYS_SUPPORT (need enough of the 90-day window filled
// in for "recent floor" to mean more than the last few readings).
const MIN_DAYS_SUPPORT = 60;
const FULL_DAYS_SUPPORT = 90;
const NEAR_SUPPORT_PCT = 2; // within this % of the 90-day low reads as "at" support

function computeSupportDistance90d(readings, percentile30d) {
  if (!readings || readings.length < 2) return null;

  const now     = Date.now();
  const current = readings[readings.length - 1]["22k"];

  const within90d = readings.filter(
    r => now - new Date(r.timestamp).getTime() <= 90 * 86400e3,
  );
  const daily90d = dedupeByISTDay(within90d);
  const nDays = daily90d.length;
  if (nDays < MIN_DAYS_SUPPORT) return null;

  const low90d      = Math.min(...daily90d.map(r => r["22k"]));
  const distPct     = ((current - low90d) / low90d) * 100;
  const nearSupport = distPct <= NEAR_SUPPORT_PCT;
  const isCheap      = typeof percentile30d === "number" && percentile30d <= CHEAP_PERCENTILE_MAX;

  let note;
  if (isCheap && nearSupport) {
    note = t("supportCheapAtSupport", { low: fmtINR(low90d), n: nDays });
  } else if (isCheap) {
    note = t("supportCheapNotAtSupport", { pct: distPct.toFixed(1), low: fmtINR(low90d) });
  } else if (nearSupport) {
    note = t("supportNotCheapAtSupport", { low: fmtINR(low90d) });
  } else {
    note = t("supportNotCheapNotAtSupport", { pct: distPct.toFixed(1), low: fmtINR(low90d), n: nDays });
  }
  if (nDays < FULL_DAYS_SUPPORT) {
    note += t("supportSuffAppend", { n: nDays });
  }

  return { distPct, low90d, nDays, note };
}

// Typical week-over-week price movement, purely historical — distinct from
// headline.vol_context's typical 5-day move (computed server-side in
// ml/volatility.py from the last 30 days, feeding the "over the past month ...
// in 5 days" note below). This one looks back further (90 days) and asks
// a different question: not "how choppy has it been lately" but "if I wait a
// week, how much has the price actually tended to move, historically". Answers
// "is waiting worth it?" without predicting anything — every comparison is
// (price today) vs (price exactly 7 calendar days earlier), median of the
// absolute differences. Median, not mean, matching this file's existing
// preference for robust-over-outlier-sensitive stats (see computeTrendResidual30d's
// own robustStd). Same MIN/FULL day-window gating convention as
// computeSupportDistance90d above.
const MIN_DAYS_MOVEMENT  = 60;
const FULL_DAYS_MOVEMENT = 90;

function computeWeeklyMovement(readings) {
  if (!readings || readings.length < 2) return null;

  const now = Date.now();
  const within90d = readings.filter(
    r => now - new Date(r.timestamp).getTime() <= FULL_DAYS_MOVEMENT * 86400e3,
  );
  const daily = dedupeByISTDay(within90d);
  const nDays = daily.length;
  if (nDays < MIN_DAYS_MOVEMENT) return null;

  // Pure UTC-millisecond arithmetic (not Date.setDate/getDate, which operate in
  // the browser's local timezone) so "7 days ago" means the same thing
  // regardless of the visitor's own timezone — only istDayKey's own IST
  // timeZone option determines which calendar day a timestamp falls on.
  const byDayKey = new Map(daily.map(r => [istDayKey(new Date(r.timestamp)), r["22k"]]));
  const diffs = [];
  for (const r of daily) {
    const weekAgo = new Date(new Date(r.timestamp).getTime() - 7 * 86400000);
    const priorPrice = byDayKey.get(istDayKey(weekAgo));
    if (priorPrice != null) diffs.push(Math.abs(r["22k"] - priorPrice));
  }
  if (diffs.length === 0) return null;

  diffs.sort((a, b) => a - b);
  const mid = Math.floor(diffs.length / 2);
  const median = diffs.length % 2 === 0 ? (diffs[mid - 1] + diffs[mid]) / 2 : diffs[mid];

  let note = t("weeklyMovementNote", { amount: fmtINR(Math.round(median)), pairs: diffs.length });
  if (nDays < FULL_DAYS_MOVEMENT) {
    note += t("weeklyMovementSuffAppend", { n: nDays });
  }

  return { median, pairs: diffs.length, nDays, note };
}

// Recent-vs-historical forecast error ratio, from drift_metrics.json — shared by the
// promoted reliability note (model-signal-section) and the methodology accordion's
// detailed drift stats, so the two never state a different number for the same
// underlying data. Raw (unrounded) numbers returned; each caller formats/rounds at
// its own display site, matching this file's existing convention elsewhere.
function computeAccuracyDrift(drift) {
  if (!Array.isArray(drift) || drift.length === 0) return null;
  const now      = Date.now();
  const recent7d = drift.filter(e => e.residual != null && now - new Date(e.ts).getTime() <= 7 * 86400e3);
  const rolling  = recent7d.length > 0
    ? recent7d.reduce((s, e) => s + Math.abs(e.residual), 0) / recent7d.length
    : null;
  const withBase = [...drift].reverse().find(e => e.baseline_mae != null);
  const baseMae  = withBase ? withBase.baseline_mae : null;
  const ratio    = rolling != null && baseMae ? rolling / baseMae : null;
  const ratioLabelKey = ratio == null ? null : (ratio < 1 ? "ratioOnTrack" : ratio <= 1.5 ? "ratioWatch" : "ratioRetrain");
  return { rolling, baseMae, ratio, ratioLabelKey };
}

// ─── PURCHASE COST ESTIMATE ───────────────────────────────────────────────────
// Itemised "what will it cost me?" estimate for a gold jewellery purchase, the
// way an Indian retail invoice is built up:
//   gold value = ratePerGram × grams
//   making     = gold value × makingPct/100 + grams × makingPerGram
//                (making charges — design-dependent, jeweller-specific; quoted
//                 either as a % of gold value or a flat ₹/gram; the caller supplies it)
//   GST        = (gold value + making) × gstPct/100   (3% on gold jewellery in India)
//   total      = gold value + making + GST
//
// GST base: 3% on the WHOLE retail transaction value, making charges included
// (HSN 7113; CBIC rate table: 1.5% CGST + 1.5% SGST). Some buyer guides quote
// "5% GST on making charges" -- that rate is for B2B job work (a jeweller
// paying an artisan to work gold the jeweller supplied), not a retail sale.
//
// No making-charge default is baked in here (it varies far too widely by design
// to assume) — both making inputs default to 0 so the bare metal+GST figure is
// the floor; the UI layer owns the default range and its framing. gstPct defaults
// to the current 3% India rate. Returns null on any invalid (non-finite / negative)
// input so the caller can show a neutral empty state rather than NaN.
function computePurchaseCost({ ratePerGram, grams, makingPct = 0, makingPerGram = 0, gstPct = 3 }) {
  const vals = [ratePerGram, grams, makingPct, makingPerGram, gstPct];
  if (!vals.every(Number.isFinite)) return null;
  if (vals.some((v) => v < 0)) return null;

  const goldValue = ratePerGram * grams;
  const making = goldValue * (makingPct / 100) + grams * makingPerGram;
  const gst = (goldValue + making) * (gstPct / 100);
  const total = goldValue + making + gst;

  return {
    goldValue: Math.round(goldValue),
    making: Math.round(making),
    gst: Math.round(gst),
    total: Math.round(total),
  };
}

// Jewellery-type making-charge PRESETS for the calculator. Ranges and typical values are
// the product owner's (GG) chosen buyer-guide ranges (2026-09-23), not a market
// measurement -- coins/plain chains sit at the low end of what a jeweller charges,
// intricate/antique work at the top; "typical" is a rounded midpoint-ish value chosen for
// display, not a computed mean. Replaces the earlier flat 6-25% range (see git history):
// a single range spanning "plain chain" to "bridal antique" invented false precision for
// buyers who know roughly what TYPE of piece they want but not a jeweller's exact %.
// "custom" carries no low/high/typical of its own -- the UI collects a single value
// (% or ₹/gram) instead; computePurchaseCostRange() special-cases it below.
const MAKING_CHARGE_PRESETS = [
  { id: "coins",      labelKey: "calcPresetCoins",      low: 3,  high: 8,  typical: 5  },
  { id: "plain",      labelKey: "calcPresetPlain",      low: 8,  high: 12, typical: 10 },
  { id: "intricate",  labelKey: "calcPresetIntricate",  low: 15, high: 25, typical: 20 },
  { id: "custom",     labelKey: "calcPresetCustom" },
];
const DEFAULT_PRESET_ID = "plain"; // "Plain bangles & rings" -- the most common retail purchase

// Typical/low/high cost breakdown for a preset, or a single (typical=low=high) breakdown
// for a custom making charge -- a preset shows a buyer the plausible spread for that
// jewellery TYPE, so low-high is tied to a named category rather than a free-form guess;
// custom is a single jeweller-quoted figure, and inventing a range around a number the
// buyer already knows exactly would only add false uncertainty. customUnit is "pct" (%
// of gold value) or "perGram" (flat ₹/gram), only consulted when presetId === "custom".
// Returns null on an unknown presetId or invalid custom input.
function computePurchaseCostRange({ ratePerGram, grams, presetId, customValue, customUnit, gstPct = 3 }) {
  if (presetId === "custom") {
    if (customUnit !== "pct" && customUnit !== "perGram") return null;
    if (!Number.isFinite(customValue) || customValue < 0) return null;
    const one = computePurchaseCost(customUnit === "pct"
      ? { ratePerGram, grams, makingPct: customValue, gstPct }
      : { ratePerGram, grams, makingPerGram: customValue, gstPct });
    return one ? { typical: one, low: one, high: one } : null;
  }
  const preset = MAKING_CHARGE_PRESETS.find((p) => p.id === presetId);
  if (!preset) return null;
  const at = (pct) => computePurchaseCost({ ratePerGram, grams, makingPct: pct, gstPct });
  const typical = at(preset.typical);
  const low = at(preset.low);
  const high = at(preset.high);
  return typical && low && high ? { typical, low, high } : null;
}

// ─── RENDERERS ────────────────────────────────────────────────────────────────

// IST calendar-day key, matching dedupeByISTDay's convention.
function istDayKey(d) {
  return d.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" });
}

// Weekday name in the active UI language — e.g. "Friday" / "शुक्रवार" — via CLDR data,
// not a lookup table. Only used for display (banner/pill text); istDayKey above stays
// en-IN unconditionally since it's purely an internal grouping key, never shown.
function weekdayLong(d) {
  const locale = currentLang === "hi" ? "hi-IN" : "en-IN";
  return d.toLocaleDateString(locale, { weekday: "long", timeZone: "Asia/Kolkata", numberingSystem: "latn" });
}

// AE1 (audit 2026-09-10): weekly-backtest.yml re-scores data/calibration_band_coverage.json's
// walk-forward coverage every Sunday -- up to ~14 days old between two successive weekly
// runs is normal (one missed cycle's worth of slack, same "N missed cycles" reasoning idiom
// as this repo's other thresholds, e.g. deadman.mjs's TANISHQ_WARN_HOURS). Older than that,
// or the file missing/malformed, means "no current measurement" -- never a signal to fall
// back to the design target (rule 98a: fail closed, not open). Returns null in every case
// where the caller must NOT assert a specific coverage percentage.
//
// GG's G4 rule (freshness audit, 2026-09-25): this is the ONE constant every accuracy/coverage
// claim page_v2 shows reads (directly here, or via RANGE_SHADOW_MAX_AGE_DAYS below, which
// derives from it rather than repeating the literal) -- the stale-banner's own confidence
// clause (renderStaleBanner) and page_v2's job 2/3 cards (computeConfidenceNote/
// computeMoveRangeJob) all call deriveMeasuredBandCoverage, so none of them can independently
// drift to a different cutoff again.
// G4 follow-up (#2049, 2026-09-25): the age check itself now lives in i18n.js's
// isMeasurementFresh (CLAIM_MAX_AGE_DAYS=14, same 14-day policy) so every accuracy/coverage
// claim on the page -- not just this one -- shares one fail-closed freshness rule. This
// constant is kept as an alias (not a second literal) so RANGE_SHADOW_MAX_AGE_DAYS below and
// any other page_v2 caller of BAND_COVERAGE_MAX_AGE_DAYS keep deriving from the same single
// source of truth instead of drifting from it.
const BAND_COVERAGE_MAX_AGE_DAYS = CLAIM_MAX_AGE_DAYS;

function deriveMeasuredBandCoverage(bandCoverage, nowMs = Date.now()) {
  if (
    !bandCoverage ||
    typeof bandCoverage.coverage !== "number" ||
    typeof bandCoverage.n !== "number" ||
    !isMeasurementFresh(bandCoverage.generated_at_utc, nowMs)
  ) {
    return null;
  }
  return { coverage: Math.round(bandCoverage.coverage * 1000) / 10, n: bandCoverage.n };
}

function renderStaleBanner(forecast, bandCoverage) {
  const banner = document.getElementById("stale-banner");
  if (!banner) return;
  // Offline banner takes precedence — "Offline" already explains staleness; don't stack both.
  const offlineBanner = document.getElementById("offline-banner");
  if (offlineBanner && !offlineBanner.hidden) return;
  // Always reset first so a refresh-error or prior stale message is cleared on success.
  banner.hidden = true;
  if (!forecast) return;
  // E2: a Tanishq reading newer than this forecast.json cycle can make the hero show
  // Tanishq's live rate while price_source still says "estimate"; an estimate banner under
  // it would contradict the hero, so the banner follows the hero's decision.
  if (heroDisplayState(allReadings, forecast).kind === "tanishq_live") return;

  // Per ADR 025, IBJA-calibrated is now the PRIMARY display path (Tanishq not
  // enriching this cycle is the expected steady state, not an error) — trust
  // inference.py's price_source gate rather than re-deriving freshness here.
  if (forecast.price_source === "ibja_calibrated" && forecast.ibja_asof) {
    const ibjaDate = new Date(forecast.ibja_asof);
    const isToday  = istDayKey(ibjaDate) === istDayKey(new Date());
    // R3: has Tanishq confirmation been silent for TIER_DEGRADED_THRESHOLD_H, not just this
    // cycle? Driven entirely by forecast.scraped_at (the same field worker-deadman's
    // Tanishq-silence channel already watches), never hand-typed.
    const latestReading = allReadings.length > 0 ? allReadings[allReadings.length - 1] : null;
    const longSilent = Boolean(forecast.scraped_at) && !isDerivedReading(latestReading)
      && (Date.now() - new Date(forecast.scraped_at).getTime()) / 3_600_000 > TIER_DEGRADED_THRESHOLD_H;
    const suffix = longSilent ? "Silent" : "";
    banner.textContent = isToday
      ? t(`bannerIbjaToday${suffix}`)
      : t(`bannerIbjaCarryForward${suffix}`, { weekday: weekdayLong(ibjaDate) });
    // band_half_width is a real, per-fit computed quantity (ml/inference.py's
    // residual_abs_quantiles, never a constant) -- forecast.nominal_coverage is
    // only used here as a presence flag ("did inference actually produce a real,
    // empirically-sized band" -- see _try_ibja_calibrated's priority order),
    // never as the rendered percentage (AE1, audit 2026-09-10: it previously WAS
    // rendered directly -- ml.calibration.NOMINAL_COVERAGE_PCT, a hardcoded
    // design target, asserted as if it were a measured accuracy claim; it could
    // never reflect a real walk-forward coverage reading even when one existed
    // and showed the band under-covering, e.g. 2026-09-06's 68.9%). The coverage
    // clause below is now sourced entirely from the actual walk-forward
    // measurement (data/calibration_band_coverage.json via
    // deriveMeasuredBandCoverage) and omitted -- not defaulted to the design
    // target -- whenever that measurement is absent, malformed, or stale.
    if (typeof forecast.nominal_coverage === "number" && typeof forecast.band_half_width === "number") {
      const measured = deriveMeasuredBandCoverage(bandCoverage);
      banner.textContent += t("calibrationConfidenceAppend", {
        amount: fmtINR(Math.round(forecast.band_half_width)),
        coverage: measured ? measured.coverage : null,
        n: measured ? measured.n : null,
      });
    }
    // One missed cycle is routine and not narrated (ADR 025); a long silence is, with its age. The
    // first-visit strip says the rate is "typically read every N h": true over a week, but wrong
    // to put above "last read 5 days ago", so it gives way to this banner.
    if (longSilent) {
      banner.textContent += t("bannerTanishqLongSilent", { rel: fmtRelative(forecast.scraped_at) });
      const strip = document.getElementById("first-visit-panel");
      if (strip) strip.hidden = true;
    }
    banner.hidden = false;
    return;
  }

  // Tier 3: both Tanishq and IBJA unavailable this cycle — live GRT/Malabar
  // consensus (ADR 026; Kalyan retired, ADR 070) is the only estimate available.
  if (forecast.price_source === "fusion_consensus") {
    banner.textContent = t("bannerFusion", { sources: fusionSourcesLabel(forecast.fusion_sources) });
    banner.hidden = false;
    return;
  }

  // Tanishq path: fresh scrape stays silent; genuinely stale (IBJA also
  // unavailable/too old) falls to the honest last-confirmed-price state.
  if (!forecast.scraped_at) return;
  // Use the fresher of forecast.scraped_at and the latest raw-price reading's
  // timestamp. ml.inference runs continue-on-error in check-price.yml, so it
  // can fail independently of the scrape step — leaving forecast.json (and
  // forecast.scraped_at) stale while prices.json keeps updating. Without this
  // fallback, this banner could show "unavailable" while the freshness pill
  // (which reads prices.json directly on this same Tanishq path) shows "ok".
  let scrapedAtMs = new Date(forecast.scraped_at).getTime();
  if (allReadings.length > 0) {
    const latestReadingMs = new Date(allReadings[allReadings.length - 1].timestamp).getTime();
    if (latestReadingMs > scrapedAtMs) scrapedAtMs = latestReadingMs;
  }
  const scrapeAgeH = (Date.now() - scrapedAtMs) / 3_600_000;
  if (scrapeAgeH <= STALE_THRESHOLD_H) return; // scraped-fresh — banner stays hidden

  banner.textContent = t("bannerStaleConfirmed", { rel: fmtRelative(forecast.scraped_at) });
  banner.hidden = false;
}

function renderFreshness(readings, forecast) {
  const pill = document.getElementById("freshness-pill");
  if (!pill) return;
  pill.classList.remove("freshness--ok", "freshness--warn", "freshness--stale");

  // Per ADR 025: reflect whichever source is actually driving the displayed
  // price, not Tanishq's scrape recency alone — Tanishq being stale is now the
  // expected steady state and must not read as a failure when IBJA is healthy.
  if (forecast && forecast.price_source === "ibja_calibrated" && forecast.ibja_asof) {
    const ibjaDate = new Date(forecast.ibja_asof);
    const isToday  = istDayKey(ibjaDate) === istDayKey(new Date());
    const rel      = fmtRelative(forecast.ibja_asof);
    if (isToday) {
      pill.className   = "freshness-pill freshness--ok";
      pill.textContent = t("freshnessEstimated", { rel });
      pill.setAttribute("aria-label", t("freshnessEstimatedAria", { rel }));
    } else {
      const dayLabel = weekdayLong(ibjaDate);
      pill.className   = "freshness-pill freshness--warn";
      pill.textContent = t("freshnessAsOfClose", { weekday: dayLabel });
      pill.setAttribute("aria-label", t("freshnessAsOfCloseAria", { weekday: dayLabel }));
    }
    return;
  }

  // Tier 3: both Tanishq and IBJA unavailable this cycle — same branch order
  // and same forecast.price_source values as renderStaleBanner, so the pill
  // and banner can never disagree about which state is active (PR #237).
  if (forecast && forecast.price_source === "fusion_consensus") {
    const rel = fmtRelative(forecast.predicted_at);
    pill.className   = "freshness-pill freshness--warn";
    pill.textContent = t("freshnessConsensus", { rel });
    pill.setAttribute("aria-label", t("freshnessConsensusAria", { rel }));
    return;
  }

  if (readings.length === 0) {
    pill.textContent = t("freshnessAwaiting");
    pill.className   = "freshness-pill";
    return;
  }
  const latest = readings[readings.length - 1];
  const ageH   = (Date.now() - new Date(latest.timestamp).getTime()) / 3_600_000;
  const rel    = fmtRelative(latest.timestamp);
  if (ageH >= 18) {
    pill.className   = "freshness-pill freshness--stale";
    pill.textContent = t("freshnessNotUpdating", { rel });
    pill.setAttribute("aria-label", t("freshnessNotUpdatingAria", { rel }));
  } else if (ageH >= 8) {
    pill.className   = "freshness-pill freshness--warn";
    pill.textContent = t("freshnessStale", { rel });
    pill.setAttribute("aria-label", t("freshnessStaleAria", { rel }));
  } else {
    pill.className   = "freshness-pill freshness--ok";
    pill.textContent = rel;
    pill.setAttribute("aria-label", t("freshnessOkAria", { rel }));
  }

  // D5: Auto-open iOS help panel when standalone + data is ≥ 12h stale,
  // but only if the user hasn't dismissed it this session (FIX 1). Only
  // reachable here (IBJA not serving an estimate) — i.e. a genuine outage.
  if (IS_STANDALONE && ageH >= 12 && !pwaHelpDismissed) {
    const panel = document.getElementById("pwa-help-panel");
    if (panel) panel.hidden = false;
  }
}

// ─── OFFLINE BANNER (Φ16) ────────────────────────────────────────────────────
// Called on init, on offline/online events, and after each successful refresh.
// Offline takes precedence over #stale-banner: the user doesn't need both.
function updateOfflineBanner() {
  const offlineBanner = document.getElementById("offline-banner");
  const staleBanner   = document.getElementById("stale-banner");
  if (!offlineBanner) return;

  if (!navigator.onLine) {
    const rel = allReadings.length > 0
      ? fmtRelative(allReadings[allReadings.length - 1].timestamp)
      : null;
    offlineBanner.textContent = rel
      ? t("offlineWithTime", { rel })
      : t("offlineNoData");
    offlineBanner.hidden = false;
    if (staleBanner) staleBanner.hidden = true;
  } else {
    offlineBanner.hidden = true;
  }
}

function renderHero(readings, forecast) {
  const skelEl        = document.getElementById("hero-skeleton");
  const eyeEl         = document.getElementById("hero-eyebrow");
  const priceEl       = document.getElementById("hero-price");
  const rangeEl       = document.getElementById("hero-estimate-range");
  const lastConfEl    = document.getElementById("hero-last-confirmed");
  const changeEl      = document.getElementById("hero-change");
  const verdictEl     = document.getElementById("verdict-banner");

  if (skelEl) skelEl.hidden = true;
  if (eyeEl)  eyeEl.hidden  = false;
  // Label line: revealed only once heroDisplayState() has decided what the figure is.
  const locEl = document.getElementById("hero-location");

  if (readings.length === 0) {
    shareState = null;
    if (locEl) locEl.hidden = true;
    priceEl.innerHTML = "—"; // XSS-safe: static literal string, no external data
    priceEl.hidden    = false;
    if (rangeEl) rangeEl.hidden = true;
    if (lastConfEl) lastConfEl.hidden = true;
    if (verdictEl) {
      document.getElementById("verdict-icon").textContent    = "○";
      document.getElementById("verdict-headline").textContent = t("verdictHeadlineUnknown");
      document.getElementById("verdict-reason").textContent  = t("heroFallbackReason");
      verdictEl.dataset.type = "unknown";
      verdictEl.hidden       = false;
    }
    return;
  }

  const latest    = readings[readings.length - 1];
  const prevPrice = displayedPrice; // capture before update — animateNumberTick uses this as fromVal
  // E2 + ADR 059: one decision (heroDisplayState) drives the figure, its label and the
  // Tanishq line together, so an estimate can never carry a Tanishq label. The label is
  // written directly (not via data-i18n) because it carries a time; applyLanguage()
  // re-runs renderHero after the static strings, so a language switch stays right.
  const hs = heroDisplayState(readings, forecast);
  if (locEl) {
    locEl.textContent = hs.labelKey ? t(hs.labelKey, hs.labelParams) : "";
    locEl.hidden = !hs.labelKey;
  }
  const hasBand = hs.kind === "estimate" && forecast && forecast.est_low != null && forecast.est_high != null;

  if (hs.kind === "empty") {
    priceEl.innerHTML = "—"; // XSS-safe: static literal string, no external data
    priceEl.hidden = false;
    if (rangeEl) rangeEl.hidden = true;
    if (lastConfEl) lastConfEl.hidden = true;
  } else if (hs.approx) {
    // Our estimate (IBJA-calibrated, fusion consensus, or IBJA-derived history after a
    // takedown). Deliberately NOT gated on est_low/est_high (G1d): a suppressed band still
    // shows the ≈ estimate, just without the range line. The bounded range is a small
    // secondary line (ADR 021 §4), never jammed into the headline.
    // XSS-safe: rupee()/fmtINR wrap numbers only.
    displayedPrice = hs.price;
    priceEl.innerHTML = `≈ ${rupee(hs.price)}`;
    priceEl.hidden = false;
    if (rangeEl) {
      if (hasBand) {
        rangeEl.textContent = t("heroEstimatedRange", { low: fmtINR(forecast.est_low), high: fmtINR(forecast.est_high) });
        rangeEl.hidden = false;
      } else {
        rangeEl.hidden = true;
      }
    }
    // The last Tanishq reading, dated and labelled as Tanishq's own listed rate -- never
    // the estimate's figure. Absent after a takedown or when the reading failed the
    // plausibility gate; figure-less when older than RETAILER_READING_MAX_AGE_H.
    if (lastConfEl) {
      if (hs.tanishqLine) {
        lastConfEl.textContent = t(hs.tanishqLine.key, hs.tanishqLine.params);
        lastConfEl.hidden = false;
      } else {
        lastConfEl.hidden = true;
      }
    }
  } else {
    // A real Tanishq reading: live (fresh) or, with no estimate available, the last one.
    // The label line says which and when; no second line repeating the same figure.
    displayedPrice = hs.price;
    if (rangeEl) rangeEl.hidden = true;
    if (lastConfEl) lastConfEl.hidden = true;
    // Φ16-4: tick when price changes on a live refresh; first render and no-change case are instant.
    // priceEl.hidden guard: element hidden means skeleton is still showing — don't animate there.
    if (prevPrice !== null && prevPrice !== hs.price && !priceEl.hidden) {
      animateNumberTick(priceEl, prevPrice, hs.price);
    } else {
      // XSS-safe: rupee() wraps a number with fmtINR (toLocaleString); numbers cannot contain HTML
      priceEl.innerHTML = rupee(hs.price);
    }
    priceEl.hidden = false;
  }

  // Other karat prices — same as above, rupee() on a number is injection-proof
  const r24 = document.getElementById("rate-24");
  const r18 = document.getElementById("rate-18");
  if (r24) r24.innerHTML = rupee(latest["24k"]);
  if (r18) r18.innerHTML = rupee(latest["18k"]);

  // Today's change: Tanishq rows only (never an IBJA-derived row), and only when the hero
  // shows Tanishq's own latest reading (hs.showChange, see heroDisplayState).
  const change = hs.showChange ? computeTodayChange(readings.filter(r => !isDerivedReading(r))) : null;
  let changeLine = null;
  if (change === null) {
    if (changeEl) changeEl.hidden = true;
  } else {
    const todayDelta = change.delta;
    const dir    = todayDelta > 0 ? "up" : todayDelta < 0 ? "down" : "flat";
    const arrow  = dir === "up" ? "↑" : dir === "down" ? "↓" : "→";
    const sign   = dir === "up" ? "+" : dir === "down" ? "−" : "";
    const amountText = todayDelta === 0 ? t("noChangeLabel") : `${sign}₹${fmtINR(Math.abs(todayDelta))}`;
    // Honest label: "today" only when measured within the same IST day; otherwise
    // "since last" (the prior reading may be from yesterday when scrapes have gapped).
    const labelText = t(change.basis === "today" ? "todayLabel" : "sinceLastLabel");
    changeEl.dataset.direction = dir;
    changeEl.querySelector(".hero-change-arrow").textContent  = arrow;
    changeEl.querySelector(".hero-change-amount").textContent = amountText;
    const labelEl = changeEl.querySelector(".hero-change-label");
    if (labelEl) labelEl.textContent = labelText;
    changeEl.hidden = false;
    changeLine = `${amountText} ${labelText}`;
  }

  // The share message mirrors exactly what is on screen now (applyLanguage re-runs renderHero).
  shareState = hs.kind === "empty" ? null : {
    price: hs.price,
    approx: Boolean(hs.approx),
    dated: hs.kind !== "tanishq_last_only", // an old reading is not stamped with today's date
    sourceLine: locEl && !locEl.hidden && locEl.textContent ? locEl.textContent : null,
    changeLine,
  };

  // Verdict and sparkline read multi-day history, so they use the chart's series (historyRows).
  // The flat-hold forecast is the displayed price: compare it only with a series it belongs to.
  const hist = historyRows(readings);
  const verdict = adjustFlatForDayMove(
    computeVerdict(hist.rows, hist.estimate ? null : forecast),
    change === null ? null : change.delta,
  );
  document.getElementById("verdict-icon").textContent    = verdict.icon;
  document.getElementById("verdict-headline").textContent = verdict.headline;
  // On the estimate series the week/month figures are not moves of the headline shop price: say so.
  document.getElementById("verdict-reason").textContent  =
    hist.estimate && verdict.type !== "unknown" ? `${verdict.reason} ${t("verdictBasisEstimate")}` : verdict.reason;
  verdictEl.dataset.type = verdict.type;
  verdictEl.hidden       = false;

  renderSparkline(hist.rows, hist.estimate);
}

// ─── PURCHASE CALCULATOR ────────────────────────────────────────────────────
// UI for computePurchaseCostRange() (defined above) — grams + a jewellery-type making-
// charge PRESET (or a custom % / ₹-per-gram figure), typical + low–high totals for three
// karats, a visible "rate used" source line, and an always-visible "estimate, not a
// quote" disclaimer. Honesty rule: the 22K figure uses exactly the same rate and the same
// isEstimateTier gate renderHero() uses for the hero price (recomputed here rather than
// shared via a module var, matching this file's existing per-render-function style) --
// when the hero price shows "≈", the calculator's 22K total carries the same "≈" and the
// same estimated-price note, so a buyer never sees a confident-looking total built on an
// estimate. 24K/18K always come from the last real Tanishq reading (latest["24k"/"18k"])
// -- same as the karat-strip cards above, which never show "≈" either; this app has never
// estimated 24K/18K independently, only 22K, so inventing an estimate qualifier for them
// here would claim more than the data supports.
const CALC_GST_PCT = 3; // India's GST rate on gold jewellery — matches computePurchaseCost's own default

function calcSelectedPresetId() {
  const checked = document.querySelector('input[name="calc-preset"]:checked');
  const val = checked && checked.value;
  return MAKING_CHARGE_PRESETS.some((p) => p.id === val) ? val : DEFAULT_PRESET_ID;
}

function calcCustomUnit() {
  const checked = document.querySelector('input[name="calc-custom-unit"]:checked');
  return checked && checked.value === "perGram" ? "perGram" : "pct";
}

function fmtINRRange(lo, hi) {
  return lo === hi ? `₹${fmtINR(lo)}` : `₹${fmtINR(lo)} – ₹${fmtINR(hi)}`;
}

// "Rate used" line shown near the results -- names WHICH source fed the 22K rate the
// totals below are built on, using the exact isEstimateTier / price_source gate
// renderHero() uses (never re-derived differently here). Distinct wording for
// ibja_calibrated vs fusion_consensus since they carry different confidence: a single-
// source calibrated estimate vs a live multi-retailer consensus.
function calcRateSourceText(isEstimateTier, forecast, rate22, readingTimestamp, derivedHistory = false) {
  if (isEstimateTier || derivedHistory) {
    const key = forecast.price_source === "fusion_consensus" ? "calcRateUsedFusion" : "calcRateUsedIbja";
    return t(key, { rate: fmtINR(rate22) });
  }
  return t("calcRateUsedTanishq", { rate: fmtINR(rate22), date: fmtDateShort(readingTimestamp) });
}

function renderCalculator(readings, forecast) {
  const skelEl         = document.getElementById("calc-skeleton");
  const resultsEl       = document.getElementById("calc-results");
  const gramsEl         = document.getElementById("calc-grams");
  const customFieldsEl  = document.getElementById("calc-custom-fields");
  const customValueEl   = document.getElementById("calc-custom-value");
  if (!resultsEl || !gramsEl || !customFieldsEl || !customValueEl) return;

  const presetId = calcSelectedPresetId();
  const isCustom = presetId === "custom";
  // The custom value/unit inputs only apply once "Custom" is selected -- kept in the DOM
  // (not removed) so a value entered there survives switching away and back, just hidden.
  customFieldsEl.hidden = !isCustom;
  const customUnit = calcCustomUnit();
  // Mode-dependent copy is set here, not via data-i18n, so it survives a
  // language switch (applyLanguage() re-runs this after applyStaticStrings()).
  document.querySelectorAll(".calc-custom-unit-label").forEach((el) => {
    el.textContent = customUnit === "perGram" ? "₹/g" : "%";
  });

  if (!readings || readings.length === 0) {
    if (skelEl) skelEl.hidden = false;
    resultsEl.innerHTML = "";
    return;
  }
  if (skelEl) skelEl.hidden = true;

  const latest = readings[readings.length - 1];
  const isEstimateTier = forecast && (
    forecast.price_source === "ibja_calibrated" || forecast.price_source === "fusion_consensus"
  ) && forecast.current_22k != null;

  const rate22 = isEstimateTier ? forecast.current_22k : latest["22k"];
  const rate24 = latest["24k"];
  const rate18 = latest["18k"];

  const grams = parseFloat(gramsEl.value);

  // grams === 0 is valid input to computePurchaseCost() (returns an all-zero
  // result, not null) -- but a ₹0 total reads as broken, not "you haven't
  // entered anything yet". Treat <= 0 (or a missing rate) as the empty state.
  const ratesOk = [rate22, rate24, rate18].every((r) => Number.isFinite(r) && r > 0);
  if (!(grams > 0) || !ratesOk) {
    // XSS-safe: t() returns a catalogue literal only.
    resultsEl.innerHTML = `<p class="calc-empty">${t("calcEmptyState")}</p>`;
    return;
  }

  const customValue = parseFloat(customValueEl.value);
  if (isCustom) {
    // Grams and rates are valid past this point, so an invalid custom value can only mean
    // a blank or negative entry -- say that, not "enter a quantity".
    const customBad = !Number.isFinite(customValue) || customValue < 0;
    customValueEl.setAttribute("aria-invalid", String(customBad));
    if (customBad) {
      resultsEl.innerHTML = `<p class="calc-empty calc-error">${t("calcCustomInvalid")}</p>`;
      return;
    }
  } else {
    customValueEl.setAttribute("aria-invalid", "false");
  }

  const costFor = (rate) => computePurchaseCostRange({
    ratePerGram: rate, grams, presetId, customValue, customUnit, gstPct: CALC_GST_PCT,
  });
  const r22 = costFor(rate22);
  const r24 = costFor(rate24);
  const r18 = costFor(rate18);

  // On the Tanishq path the 22K rate is the latest confirmed reading; past the
  // same STALE_THRESHOLD_H the page's stale-banner uses, say how old it is.
  // (The estimate tier already carries its own "≈" note below.)
  const latestAgeH = (Date.now() - new Date(latest.timestamp).getTime()) / 3_600_000;
  const staleNote = !isEstimateTier && latestAgeH > STALE_THRESHOLD_H
    ? `<p class="calc-estimated-note">${t("calcStaleNote", { rel: fmtRelative(latest.timestamp) })}</p>`
    : "";

  const rateSourceText = calcRateSourceText(isEstimateTier, forecast, rate22, latest.timestamp, isDerivedReading(latest));

  // Making-charge row label: presets show "Making charge (N%)" against the preset's own
  // typical %; custom shows the same when quoted as a %, or the plain label when quoted
  // ₹/gram (no % to name). Presets carry their own "Range ..." line right under the row,
  // same pattern as the total's range line below -- inline next to the amount used to
  // wrap onto its own line at narrow widths (e.g. 375px), reading as garbled two-line
  // cell text instead of a clean row; custom never shows a range -- a single jeweller-
  // quoted figure has no invented range around it.
  const preset = MAKING_CHARGE_PRESETS.find((p) => p.id === presetId);
  const makingLabel = !isCustom
    ? t("calcRowMakingWithPct", { pct: preset.typical })
    : customUnit === "pct"
      ? t("calcRowMakingWithPct", { pct: customValue })
      : t("calcRowMaking");
  const makingRangeLine = !isCustom
    ? `<p class="calc-result-range">${t("calcRangeLabel", { range: fmtINRRange(r22.low.making, r22.high.making) })}</p>`
    : "";

  // XSS-safe: every interpolated value is either fmtINR(number)/fmtINRRange(numbers) or a
  // t() catalogue literal — no external data reaches this template.
  resultsEl.innerHTML = `
    <p class="calc-rate-used">${rateSourceText}</p>
    <div class="calc-result-card">
      <div class="calc-result-karat">${isEstimateTier ? "≈ " : ""}${t("calcKaratLabel22")}</div>
      <div class="calc-result-row"><span>${t("calcRowGoldValue")}</span><span>₹${fmtINR(r22.typical.goldValue)}</span></div>
      ${r22.typical.making > 0 ? `<div class="calc-result-row"><span>${makingLabel}</span><span>₹${fmtINR(r22.typical.making)}</span></div>${makingRangeLine}` : ""}
      <div class="calc-result-row"><span>${t("calcRowGst", { pct: CALC_GST_PCT })}</span><span>₹${fmtINR(r22.typical.gst)}</span></div>
      <div class="calc-result-row calc-result-row--total"><span>${t("calcRowTotal")}</span><span>₹${fmtINR(r22.typical.total)}</span></div>
      ${!isCustom ? `<p class="calc-result-range">${t("calcRangeLabel", { range: fmtINRRange(r22.low.total, r22.high.total) })}</p>` : ""}
      <p class="calc-estimate-label">${t("calcEstimateStoresVary")}</p>
      ${isEstimateTier ? `<p class="calc-estimated-note">${t("calcEstimatedNote")}</p>` : staleNote}
      <p class="calc-disclaimer">${t("calcDisclaimer")}</p>
    </div>
    <p class="calc-other-karats">${t("calcOtherKaratsRange", {
      k24: fmtINRRange(r24.low.total, r24.high.total),
      k18: fmtINRRange(r18.low.total, r18.high.total),
    })}</p>
  `;
}

function bindCalculatorInputs() {
  const gramsEl       = document.getElementById("calc-grams");
  const customValueEl = document.getElementById("calc-custom-value");
  if (!gramsEl || !customValueEl) return;
  const onInput = () => renderCalculator(allReadings, lastForecast);
  [gramsEl, customValueEl].forEach((el) => el.addEventListener("input", onInput));
  document.querySelectorAll('input[name="calc-preset"]').forEach((radio) => {
    radio.addEventListener("change", onInput);
  });
  document.querySelectorAll('input[name="calc-custom-unit"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      // Switching units makes the old number meaningless (8% != ₹8/g) -- reset to a
      // sane default for the new unit rather than reinterpret the same figure.
      const perGram = calcCustomUnit() === "perGram";
      customValueEl.value = perGram ? "400" : "10";
      customValueEl.step  = perGram ? "10" : "0.5";
      customValueEl.max   = perGram ? "10000" : "100";
      onInput();
    });
  });
}

// ─── BILL CHECKER (flag bill_checker) ─────────────────────────────────────────
// Redoes a jeweller's bill from the numbers printed on it. It answers three questions and nothing
// else: does the bill add up, how does its gold rate compare with this page's rate for the same
// purity, and what is its making charge as a % of the gold value. It never says a bill is fair or a
// jeweller is dishonest: stones, wastage and store policy are not visible here.
//
// GST, from official texts read on 2026-12-26 (docs/GST_ON_JEWELLERY.md quotes them):
//   * finished jewellery (heading 7113) is 3% of the TOTAL value, whether making is shown separately
//     or not (CBIC FAQ on gems and jewellery, Q7). Stones set in the piece are part of that value.
//   * charges the seller makes up to delivery are part of the value (CGST Act s.15(2)(c)), but some bills
//     show hallmarking with its own GST. That is the bill's choice, so the reader says which.
// Not covered, and said on the page: loose stones, and making on gold the buyer brings.
//
// Input: { grams, ratePerGram, makingValue, makingUnit: "pct" | "perGram" | "total", stones, other,
//          otherGst: "with" (3% with the rest) | "own" (GST already in the amount), billTotal }.
// Returns { error: field } for the first bad field, else the recomputed bill.
const BILL_TOLERANCE_RS = 10; // per-line rounding on a printed bill; anything above is shown as a gap
const JOB_WORK_GST_PCT = 5; // for a goldsmith's job work, not for selling jewellery; some bills use it on making

const BILL_MAX = 1e9; // above this it is a typing slip, and the sums stop meaning anything

function computeBillCheck({ grams, ratePerGram, makingValue, makingUnit, stones = 0, other = 0, otherGst = "with", billTotal, gstPct = CALC_GST_PCT }) {
  const positive = { grams, ratePerGram, billTotal };
  for (const [field, v] of Object.entries(positive)) {
    if (!Number.isFinite(v) || v <= 0 || v > BILL_MAX) return { error: field };
  }
  if (!Number.isFinite(makingValue) || makingValue < 0 || makingValue > BILL_MAX) return { error: "makingValue" };
  if (!Number.isFinite(stones) || stones < 0 || stones > BILL_MAX) return { error: "stones" };
  if (!Number.isFinite(other) || other < 0 || other > BILL_MAX) return { error: "other" };
  if (!["with", "own"].includes(otherGst)) return { error: "otherGst" };
  if (!["pct", "perGram", "total"].includes(makingUnit)) return { error: "makingUnit" };
  const goldValue = grams * ratePerGram;
  const making = makingUnit === "pct" ? goldValue * (makingValue / 100)
    : makingUnit === "perGram" ? grams * makingValue : makingValue;
  const gst = (goldValue + making + stones + (otherGst === "with" ? other : 0)) * (gstPct / 100);
  const expected = goldValue + making + stones + other + gst;
  const gap = Math.round((billTotal - expected) * 100) / 100; // to the paisa; positive: the bill asks for more than its own numbers give
  const extraAtJobRate = making * ((JOB_WORK_GST_PCT - gstPct) / 100);
  return {
    // the gap is what 5% instead of 3% on the making charge would add (and is not just rounding)
    makingAtJobRate: extraAtJobRate > 2 * BILL_TOLERANCE_RS && Math.abs(gap - extraAtJobRate) <= BILL_TOLERANCE_RS,
    stones: Math.round(stones),
    goldValue: Math.round(goldValue),
    making: Math.round(making),
    makingPct: (making / goldValue) * 100,
    other: Math.round(other),
    gst: Math.round(gst),
    expected: Math.round(expected),
    gap: Math.round(gap),
    addsUp: Math.abs(gap) <= BILL_TOLERANCE_RS,
  };
}

// This page's rate for a purity, with what it is: 22K may be today's estimate (same gate as the hero
// and the calculator); 24K and 18K are only ever Tanishq's last reading, never estimated.
function billReferenceRate(karat, readings, forecast) {
  if (!readings || readings.length === 0) return null;
  const latest = readings[readings.length - 1];
  const estimate = Boolean(forecast && forecast.current_22k != null
    && (forecast.price_source === "ibja_calibrated" || forecast.price_source === "fusion_consensus"));
  const rate = karat === 22 && estimate ? forecast.current_22k : latest[`${karat}k`];
  if (!Number.isFinite(rate) || rate <= 0) return null;
  return { rate, estimate: (karat === 22 && estimate) || isDerivedReading(latest), timestamp: latest.timestamp };
}

function billNumber(id) {
  const el = document.getElementById(id);
  const raw = el ? String(el.value).trim() : "";
  return raw === "" ? NaN : Number(raw);
}

function renderBillResults() {
  const out = document.getElementById("bill-results");
  if (!out) return;
  const ids = { grams: "bill-grams", ratePerGram: "bill-rate", makingValue: "bill-making", stones: "bill-stones", other: "bill-other", billTotal: "bill-total" };
  const input = Object.fromEntries(Object.entries(ids).map(([k, id]) => [k, billNumber(id)]));
  for (const k of ["stones", "other"]) { // optional fields
    if (document.getElementById(ids[k]).value.trim() === "" && !document.getElementById(ids[k]).validity.badInput) input[k] = 0;
  }
  input.makingUnit = document.getElementById("bill-making-unit").value;
  input.otherGst = document.getElementById("bill-other-gst").value;
  const r = computeBillCheck(input);
  const filled = ["grams", "ratePerGram", "makingValue", "billTotal"].every((k) => !Number.isNaN(input[k]));
  // Only a value the reader typed can be wrong; an empty field is simply not filled in yet.
  for (const [k, id] of Object.entries(ids)) {
    const typed = !Number.isNaN(input[k]) || document.getElementById(id).validity.badInput; // "1e" reads as NaN
    document.getElementById(id).setAttribute("aria-invalid", String(r.error === k && typed));
  }
  if (r.error) {
    out.innerHTML = `<p class="calc-empty${filled ? " calc-error" : ""}">${t(filled ? "billInvalid" : "billEmpty")}</p>`;
    return;
  }
  const karat = Number(document.getElementById("bill-karat").value);
  const ref = billReferenceRate(karat, allReadings, lastForecast);
  const row = (label, value, cls = "") => `<div class="calc-result-row${cls}"><span>${label}</span><span>${value}</span></div>`;
  const rs = (n) => `₹${fmtINR(n)}`;
  const sumLine = r.addsUp
    ? t("billAddsUp", { tol: BILL_TOLERANCE_RS })
    : t(r.gap > 0 ? "billHigher" : "billLower", { gap: fmtINR(Math.abs(r.gap)) });
  let rateLine = t("billRateUnknown", { karat });
  if (ref) {
    const diff = Math.round(input.ratePerGram - ref.rate);
    const pct = (Math.abs(diff) / ref.rate * 100).toFixed(1);
    const source = ref.estimate ? t("billRefEstimate") : t("billRefTanishq", { date: fmtDateShort(ref.timestamp) });
    rateLine = diff === 0
      ? t("billRateSame", { karat, rate: fmtINR(ref.rate), source })
      : t(diff > 0 ? "billRateHigher" : "billRateLower", { karat, rate: fmtINR(ref.rate), diff: fmtINR(Math.abs(diff)), pct, source });
  }
  // XSS-safe: only fmtINR()/toFixed() of numbers and t() catalogue strings are interpolated.
  out.innerHTML = `
    <p class="calc-estimate-label" data-bill-sum="${r.addsUp ? "ok" : r.gap > 0 ? "higher" : "lower"}">${sumLine}</p>
    <div class="calc-result-card">
      ${row(t("calcRowGoldValue"), rs(r.goldValue))}
      ${row(t("calcRowMakingWithPct", { pct: r.makingPct.toFixed(1) }), rs(r.making))}
      ${r.stones > 0 ? row(t("billStonesRow"), rs(r.stones)) : ""}
      ${r.other > 0 ? row(t(input.otherGst === "own" ? "billOtherRowOwnGst" : "billOtherRow"), rs(r.other)) : ""}
      ${row(t("calcRowGst", { pct: CALC_GST_PCT }), rs(r.gst))}
      ${row(t("billRecomputed"), rs(r.expected), " calc-result-row--total")}
    </div>
    ${r.makingAtJobRate ? `<p class="calc-disclaimer" data-bill-job-rate>${t("billMakingAt5")}</p>` : ""}
    <p class="calc-disclaimer">${rateLine}</p>
    <p class="calc-disclaimer">${t("billMakingNote", { pct: r.makingPct.toFixed(1) })}</p>
    <p class="calc-disclaimer">${t("billDisclaimer")}</p>`;
}

// Builds the section after the calculator. No-op while the flag is off, so a visitor's page has no
// trace of it. Rebuilt on a language switch; what the reader typed is carried over.
function renderBillChecker() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("bill_checker")) return;
  const calc = document.getElementById("calculator-section");
  if (!calc) return;
  const old = document.getElementById("bill-section");
  const kept = {};
  if (old) old.querySelectorAll("input, select").forEach((el) => { kept[el.id] = el.value; });
  const field = (id, labelKey) => `
    <div class="calc-input-group">
      <label for="${id}">${t(labelKey)}</label>
      <input type="number" id="${id}" class="calc-input" inputmode="decimal" min="0" step="any" autocomplete="off">
    </div>`;
  const section = document.createElement("section");
  section.id = "bill-section";
  section.className = "calculator-section";
  section.setAttribute("aria-labelledby", "bill-heading");
  // XSS-safe: ids are literals and t() returns catalogue strings.
  section.innerHTML = `
    <h2 id="bill-heading">${t("billHeading")}</h2>
    <div class="calculator-card">
      <p class="calc-disclaimer bill-intro">${t("billIntro")}</p>
      <div class="calc-inputs">
        <div class="calc-input-group">
          <label for="bill-karat">${t("billKaratLabel")}</label>
          <select id="bill-karat" class="calc-input">
            ${[22, 24, 18].map((karat) => `<option value="${karat}">${t("billKaratOption", { karat })}</option>`).join("")}
          </select>
        </div>
        ${field("bill-grams", "billGramsLabel")}
        ${field("bill-rate", "billRateLabel")}
        ${field("bill-making", "calcCustomValueLabel")}
        <div class="calc-input-group">
          <label for="bill-making-unit">${t("billMakingUnitLabel")}</label>
          <select id="bill-making-unit" class="calc-input">
            <option value="pct">${t("calcMakingModePct")}</option>
            <option value="perGram">${t("calcMakingModePerGram")}</option>
            <option value="total">${t("billMakingUnitTotal")}</option>
          </select>
        </div>
        ${field("bill-stones", "billStonesLabel")}
        ${field("bill-other", "billOtherLabel")}
        <div class="calc-input-group">
          <label for="bill-other-gst">${t("billOtherGstLabel")}</label>
          <select id="bill-other-gst" class="calc-input">
            <option value="with">${t("billOtherGstWith")}</option>
            <option value="own">${t("billOtherGstOwn")}</option>
          </select>
        </div>
        ${field("bill-total", "billTotalLabel")}
      </div>
      <div id="bill-results" aria-live="polite"></div>
      <p class="calc-disclaimer">${t("billGstNote")}</p>
      <p class="calc-disclaimer">${t("billScope")}</p>
    </div>`;
  if (old) old.replaceWith(section);
  else calc.after(section);
  section.querySelectorAll("input, select").forEach((el) => {
    if (kept[el.id] !== undefined) el.value = kept[el.id];
    el.addEventListener("input", renderBillResults);
  });
  renderBillResults();
}

// ─── OLD-GOLD EXCHANGE (flag old_gold) ────────────────────────────────────────
// What a piece of old gold comes to in an exchange, and what is then left to pay on a new piece. Runs
// only in the browser. It states sums, never whether to exchange or where.
//
// Sources, all quoted in docs/OLD_GOLD_EXCHANGE.md (read on 2026-12-26):
//   * the deduction differs by shop and there is no official figure, so there is NO default (GG,
//     2026-12-27): until the reader types one, only the value before any deduction is shown. The two
//     published figures appear in a note, as dated examples;
//   * GST on the new piece is on its full price, not on the difference (CGST Rule 27, illustration 1).

// Input: { grams, ratePerGram, cutPct, newPrice (before GST, 0 = none) }. Taking the % off the weight or off
// the value gives the same amount. pay < 0: the old gold is worth more than the new piece costs.
function computeOldGold({ grams, ratePerGram, cutPct, newPrice = 0, gstPct = CALC_GST_PCT }) {
  for (const [field, v] of Object.entries({ grams, ratePerGram })) {
    if (!Number.isFinite(v) || v <= 0 || v > BILL_MAX) return { error: field };
  }
  if (!Number.isFinite(cutPct) || cutPct < 0 || cutPct > 100) return { error: "cutPct" };
  if (!Number.isFinite(newPrice) || newPrice < 0 || newPrice > BILL_MAX) return { error: "newPrice" };
  const full = grams * ratePerGram;
  const credit = full * (1 - cutPct / 100);
  const gst = newPrice * (gstPct / 100);
  return {
    full: Math.round(full),
    cut: Math.round(full - credit),
    credit: Math.round(credit),
    gst: Math.round(gst),
    newTotal: Math.round(newPrice + gst),
    pay: Math.round(newPrice + gst - credit),
  };
}

function renderOldGoldResults() {
  const out = document.getElementById("oldgold-results");
  if (!out) return;
  const ids = { grams: "oldgold-grams", ratePerGram: "oldgold-rate", cutPct: "oldgold-cut", newPrice: "oldgold-new" };
  const typed = (k) => { // "1e" reads as empty, but it is not
    const el = document.getElementById(ids[k]);
    return el.value.trim() !== "" || el.validity.badInput;
  };
  const input = Object.fromEntries(Object.entries(ids).map(([k, id]) => [k, billNumber(id)]));
  const karat = Number(document.getElementById("oldgold-karat").value);
  const ref = billReferenceRate(karat, allReadings, lastForecast);
  const ownRate = typed("ratePerGram");
  if (!ownRate) input.ratePerGram = ref ? ref.rate : NaN;
  if (!typed("newPrice")) input.newPrice = 0;
  const cutTyped = typed("cutPct");
  if (!cutTyped) input.cutPct = 0; // for the value before any deduction; nothing after it is shown
  const r = computeOldGold(input);
  const { error } = r;
  for (const [k, id] of Object.entries(ids)) {
    document.getElementById(id).setAttribute("aria-invalid", String(error === k && typed(k)));
  }
  if (error) {
    const key = typed(error) ? "oldGoldInvalid" : error === "ratePerGram" && typed("grams") ? "oldGoldNoRate" : "oldGoldEmpty";
    out.innerHTML = `<p class="calc-empty${typed(error) ? " calc-error" : ""}">${t(key, { karat })}</p>`;
    return;
  }
  const row = (label, value, cls = "") => `<div class="calc-result-row${cls}"><span>${label}</span><span>${value}</span></div>`;
  const rs = (n) => `₹${fmtINR(n)}`;
  const total = " calc-result-row--total";
  const after = cutTyped
    ? row(t("oldGoldCutRow", { pct: input.cutPct }), `−${rs(r.cut)}`) + row(t("oldGoldWorth"), rs(r.credit), total)
    : "";
  const pay = cutTyped && input.newPrice > 0 ? `
    <div class="calc-result-card" data-oldgold-pay>
      ${row(t("oldGoldNewRow"), rs(input.newPrice))}
      ${row(t("oldGoldGstRow", { pct: CALC_GST_PCT }), rs(r.gst))}
      ${row(t(r.pay < 0 ? "oldGoldLeftOver" : "oldGoldPay"), rs(Math.abs(r.pay)), total)}
    </div>` : "";
  const source = ownRate ? t("oldGoldOwnRate", { rate: fmtINR(input.ratePerGram) })
    : t("oldGoldPageRate", { karat, rate: fmtINR(ref.rate), source: ref.estimate ? t("billRefEstimate") : t("billRefTanishq", { date: fmtDateShort(ref.timestamp) }) });
  // XSS-safe: only fmtINR() of numbers, numbers and t() catalogue strings are interpolated.
  out.innerHTML = `
    <div class="calc-result-card" data-oldgold-full="${r.full}"${cutTyped ? ` data-oldgold-worth="${r.credit}"` : ""}>
      ${row(t("oldGoldFull"), rs(r.full))}${after}
    </div>${pay}
    ${cutTyped ? "" : `<p class="calc-disclaimer">${t("oldGoldNeedCut")}</p>`}
    <p class="calc-disclaimer">${source}</p>`;
}

// Builds the section after the bill checker (or the calculator). No-op while the flag is off. Rebuilt on
// a language switch; what the reader typed is carried over.
function renderOldGold() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("old_gold")) return;
  const after = document.getElementById("bill-section") || document.getElementById("calculator-section");
  if (!after) return;
  const old = document.getElementById("oldgold-section");
  const kept = {};
  if (old) old.querySelectorAll("input, select").forEach((el) => { kept[el.id] = el.value; });
  const field = (id, labelKey, hintKey) => `
    <div class="calc-input-group">
      <label for="${id}">${t(labelKey)}</label>
      <input type="number" id="${id}" class="calc-input" inputmode="decimal" min="0" step="any" autocomplete="off"${hintKey ? ` aria-describedby="${id}-hint"` : ""}>
      ${hintKey ? `<p id="${id}-hint" class="calc-disclaimer calc-hint">${t(hintKey)}</p>` : ""}
    </div>`;
  const section = document.createElement("section");
  section.id = "oldgold-section";
  section.className = "calculator-section";
  section.setAttribute("aria-labelledby", "oldgold-heading");
  // XSS-safe: ids are literals and t() returns catalogue strings.
  section.innerHTML = `
    <h2 id="oldgold-heading">${t("oldGoldHeading")}</h2>
    <div class="calculator-card">
      <p class="calc-disclaimer bill-intro">${t("oldGoldIntro")}</p>
      <div class="calc-inputs">
        <div class="calc-input-group">
          <label for="oldgold-karat">${t("oldGoldKaratLabel")}</label>
          <select id="oldgold-karat" class="calc-input">
            ${[22, 24, 18].map((karat) => `<option value="${karat}">${t("billKaratOption", { karat })}</option>`).join("")}
          </select>
        </div>
        ${field("oldgold-grams", "oldGoldGramsLabel")}
        ${field("oldgold-rate", "oldGoldRateLabel")}
        ${field("oldgold-cut", "oldGoldCutLabel", "oldGoldCutHint")}
        ${field("oldgold-new", "oldGoldNewLabel")}
      </div>
      <div id="oldgold-results" aria-live="polite"></div>
      <p class="calc-disclaimer">${t("oldGoldExamples")}</p>
      <p class="calc-disclaimer">${t("oldGoldGstNote")}</p>
      <p class="calc-disclaimer">${t("oldGoldScope")}</p>
    </div>`;
  if (old) old.replaceWith(section);
  else after.after(section);
  section.querySelectorAll("input, select").forEach((el) => {
    if (kept[el.id] !== undefined) el.value = kept[el.id];
    el.addEventListener("input", renderOldGoldResults);
  });
  renderOldGoldResults();
}

// ─── SILVER RATE (flag silver_rate) ───────────────────────────────────────────
// IBJA's silver 999 rate, its change since the previous day's afternoon rate, and a chart. A published
// rate only: no forecast, no verdict, no advice. The file is written by ml/silver.py.
const SILVER_URL = "data/silver_rate.json";
const SILVER_OLD_DAYS = 5; // IBJA's longest normal break (weekend plus holidays) in the four months to 2026-12-24
let silverData  = null;  // null: loading, false: not available
let silverChart = null;

// The file if every field is what the section shows, else null. Pure.
function silverValidate(d) {
  const day = (s) => typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(Date.parse(s));
  const rate = (n) => Number.isFinite(n) && n > 0;
  if (!d || d.schema !== 1 || !day(d.date) || !["am", "pm"].includes(d.fix) || !rate(d.per_kg)) return null;
  if (d.change !== null && !(d.change && Number.isFinite(d.change.per_kg) && day(d.change.since))) return null;
  if (!rate(d.chart_step) || !Array.isArray(d.chart) || !d.chart.every((p) => Array.isArray(p) && day(p[0]) && rate(p[1]))) return null;
  return d;
}

// Whole IST calendar days from the rate's date to now. Pure.
function silverAgeDays(date, nowMs = Date.now()) {
  const today = new Date(nowMs).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
  return Math.round((Date.parse(today) - Date.parse(date)) / 86_400_000);
}

function silverBody(d, nowMs = Date.now()) {
  if (d === null) return `<div class="calc-skeleton" aria-hidden="true"><div class="skeleton-line"></div></div>`;
  if (!d) return `<p class="calc-empty">${t("silverError")}</p>`;
  const small = (n) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const date = (s) => fmtDateShort(s, true);
  const age = silverAgeDays(d.date, nowMs);
  const move = d.change && d.change.per_kg;
  const change = !d.change ? "" : move === 0
    ? t("silverSame", { date: date(d.change.since) })
    : t(move > 0 ? "silverUp" : "silverDown", {
        delta: fmtINR(Math.abs(move)),
        pct: Math.abs(100 * move / (d.per_kg - move)).toFixed(1),
        date: date(d.change.since),
      });
  const note = age > SILVER_OLD_DAYS ? t("silverOld", { days: age }) : age > 0 ? t("silverLatest") : "";
  // XSS-safe: only validated numbers and dates, formatted here, and t() catalogue strings are interpolated.
  return `
    <p class="silver-rate" data-silver-per-kg="${d.per_kg}">₹${fmtINR(d.per_kg)} <span class="silver-unit">${t("silverPerKg")}</span></p>
    <p class="silver-small">${t("silverSmall", { ten: small(d.per_kg / 100), one: small(d.per_kg / 1000) })}</p>
    <p class="silver-when">${t(d.fix === "am" ? "silverWhenAm" : "silverWhenPm", { date: date(d.date) })}</p>
    ${change ? `<p class="silver-change">${change}</p>` : ""}
    ${note ? `<p class="calc-disclaimer${age > SILVER_OLD_DAYS ? " calc-error" : ""}" data-silver-note>${note}</p>` : ""}`;
}

function renderSilverChart(d) {
  const wrap = document.getElementById("silver-chart-wrap");
  if (silverChart) { silverChart.destroy(); silverChart = null; }
  const show = Boolean(d) && d.chart.length > 1 && chartLibAvailable();
  wrap.hidden = !show;
  document.getElementById("silver-chart-note").hidden = !show;
  if (!show) return;
  const points = d.chart.map(([day, v]) => ({ x: Date.parse(day), y: v }));
  const withYear = spansYears(points.map((p) => p.x));
  const { axis, grid } = getChartColors();
  const font = { family: "DM Sans", size: 11 };
  silverChart = new Chart(document.getElementById("silver-chart"), {
    type: "line",
    data: { datasets: [{
      label: t("silverHeading"), data: points, borderColor: axis, borderWidth: 1.5, tension: 0, fill: false,
      pointRadius: points.map((_, i) => (i === points.length - 1 ? 4 : 0)), pointHoverRadius: 4,
      pointBackgroundColor: axis, pointBorderWidth: 0, spanGaps: CHART_MAX_JOIN_MS,
    }] },
    options: {
      responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { displayColors: false, callbacks: {
          title: (items) => (items.length ? chartTickLabel(items[0].parsed.x, true) : ""),
          label: (c) => `≈ ₹${fmtINR(c.parsed.y)} ${t("silverPerKg")}`,
        } },
      },
      scales: {
        x: { type: "linear", min: points[0].x, max: points[points.length - 1].x, grid: { color: "transparent" }, border: { color: grid },
          ticks: { color: axis, maxTicksLimit: 5, font, callback: (v) => chartTickLabel(v, withYear) } },
        y: { grid: { color: hexToRgba(grid, 0.5) }, border: { display: false }, ticks: { color: axis, font, callback: (v) => "₹" + fmtINR(v) } },
      },
    },
  });
}

// Builds the section after the trend chart. No-op while the flag is off. Rebuilt on a language switch.
function renderSilver() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("silver_rate")) return;
  const after = document.getElementById("section-trend");
  if (!after) return;
  let section = document.getElementById("silver-section");
  if (!section) {
    section = document.createElement("section");
    section.id = "silver-section";
    section.className = "chart-section";
    section.setAttribute("aria-labelledby", "silver-heading");
    after.after(section);
  }
  if (silverChart) { silverChart.destroy(); silverChart = null; }
  section.innerHTML = `
    <h2 id="silver-heading">${t("silverHeading")}</h2>
    <p class="section-karat-note">${t("silverSource")}</p>
    <div class="calculator-card" id="silver-body" aria-live="polite">${silverBody(silverData)}</div>
    <p class="section-karat-note" id="silver-chart-note" hidden>${silverData ? t("silverChartNote", { step: fmtINR(silverData.chart_step) }) : ""}</p>
    <div class="chart-wrap" id="silver-chart-wrap" hidden><canvas id="silver-chart" role="img" aria-label="${t("silverChartAria")}"></canvas></div>
    <p class="section-karat-note">${t("silverScope")}</p>`;
  // This also runs inside the page's first load and its language switch, ahead of gold sections.
  try { renderSilverChart(silverData); } catch { document.getElementById("silver-chart-wrap").hidden = true; }
}

// Fetched on its own, so a silver problem never touches the gold page. A failed re-fetch keeps the last rate.
async function loadSilver() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("silver_rate")) return;
  const d = silverValidate(await loadJSON(SILVER_URL).catch(() => null));
  if (d || !silverData) silverData = d || false;
  renderSilver();
}

function renderSparkline(readings, estimate = false) {
  const wrap    = document.getElementById("sparkline-wrap");
  const svgEl   = document.getElementById("sparkline");
  const rangeEl = document.getElementById("sparkline-range");

  // The same week the verdict above it measures (weekAgoReading): a rolling 168 h window from now
  // started a day later every evening on the daily estimate series (verifier on #3597).
  const now  = Date.now();
  const from = weekAgoReading(readings);
  const pts  = dedupeByISTDay(from
    ? readings.filter(r => r.timestamp >= from.timestamp)
    : readings.filter(r => now - new Date(r.timestamp).getTime() <= 7 * 86400e3));
  if (pts.length < 2) { wrap.hidden = true; return; }

  const prices = pts.map(p => p["22k"]);
  const min22k = Math.min(...prices);
  const max22k = Math.max(...prices);
  const span   = max22k - min22k || 1;

  const W = 300, H = 56, PX = 2, PY = 6;
  const toX = (i) => PX + (i / (prices.length - 1)) * (W - 2 * PX);
  const toY = (p) => PY + (1 - (p - min22k) / span) * (H - 2 * PY);

  const coords   = prices.map((p, i) => `${toX(i).toFixed(1)},${toY(p).toFixed(1)}`);
  const firstX   = coords[0].split(",")[0];
  const lastX    = coords[coords.length - 1].split(",")[0];
  const fillPath = `M ${coords[0]} L ${coords.slice(1).join(" L ")} L ${lastX},${H} L ${firstX},${H} Z`;

  const trendDown = prices[prices.length - 1] <= prices[0];
  const lineClr   = trendDown ? "#6a9a72" : "#c66a4b";
  const fillClr   = trendDown ? "rgba(106,154,114,0.18)" : "rgba(198,106,75,0.15)";
  const netChange = prices[prices.length - 1] - prices[0];

  svgEl.setAttribute("aria-label", t("sparklineAria", {
    dir: trendDown ? t("trendDirDown") : t("trendDirUp"),
    delta: fmtINR(Math.abs(Math.round(netChange))),
  }));
  // XSS-safe: all interpolated values are derived from numeric price data
  // (coords = toFixed(1) floats, fillClr/lineClr = hardcoded rgba/hex literals).
  svgEl.innerHTML = `
    <path d="${fillPath}" fill="${fillClr}" stroke="none"/>
    <polyline points="${coords.join(" ")}" fill="none" stroke="${lineClr}"
              stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>
  `;

  rangeEl.textContent = t(estimate ? "sparklineRangeEstimate" : "sparklineRange", { min: fmtINR(min22k), max: fmtINR(max22k) });
  wrap.hidden = false;
}

// The basis line under the comparison cards: empty unless the cards are measured on the IBJA-based
// estimate, then names it with its newest price and IST day. Pure apart from t()/currentLang.
// heroIsShop: the headline shows a Tanishq (shop) price; only then does the line add "not the shop
// price at the top" (when the headline is itself the estimate, that clause would be false).
function comparisonBasisNote(hist, heroIsShop = false) {
  if (!hist || !hist.estimate || !hist.rows.length) return "";
  const last = hist.rows[hist.rows.length - 1];
  const args = { price: fmtINR(karatValue(last)), date: fmtDateShort(last.timestamp) };
  return t(heroIsShop ? "cmpBasisEstimate" : "cmpBasisEstimateOnly", args);
}

function renderComparisons(readings) {
  const section = document.getElementById("comparison-section");
  const hist    = historyRows(readings);
  const cmp     = computeComparisons(hist.rows);
  if (!cmp || hist.rows.length < 2) { section.hidden = true; return; }

  function setCard(valueId, subId, cardId, delta, avgLabel) {
    const valEl  = document.getElementById(valueId);
    const subEl  = document.getElementById(subId);
    const card   = document.getElementById(cardId);
    if (delta === null) {
      valEl.textContent        = "—";
      subEl.textContent        = t("cmpNotEnoughData");
      card.dataset.sentiment   = "neutral";
      return;
    }
    const abs = fmtINR(Math.abs(delta));
    if (delta < 0) {
      valEl.textContent      = `−₹${abs}`;
      subEl.textContent      = t("cmpCheaperThan", { avgLabel });
      card.dataset.sentiment = "good";
    } else if (delta > 0) {
      valEl.textContent      = `+₹${abs}`;
      subEl.textContent      = t("cmpPricierThan", { avgLabel });
      card.dataset.sentiment = "caution";
    } else {
      valEl.textContent      = t("cmpAtAvg");
      subEl.textContent      = avgLabel;
      card.dataset.sentiment = "neutral";
    }
  }

  setCard("cmp-7d-value",  "cmp-7d-sub",  "cmp-7d",  cmp.vs7d,  t("avgLabel7d"));
  setCard("cmp-30d-value", "cmp-30d-sub", "cmp-30d", cmp.vs30d, t("avgLabel30d"));

  const lowVal  = document.getElementById("cmp-low-value");
  const lowSub  = document.getElementById("cmp-low-sub");
  const lowCard = document.getElementById("cmp-low");
  if (cmp.vsLow === null) {
    lowVal.textContent        = "—";
    lowSub.textContent        = "";
    lowCard.dataset.sentiment = "neutral";
  } else if (cmp.vsLow === 0) {
    lowVal.textContent        = t("cmpAtLow");
    lowSub.textContent        = t("cmpLowestPrice");
    lowCard.dataset.sentiment = "good";
  } else {
    lowVal.textContent        = `+₹${fmtINR(cmp.vsLow)}`;
    lowSub.textContent        = t("cmpAboveLowest");
    lowCard.dataset.sentiment = cmp.vsLow < 300 ? "neutral" : "caution";
  }

  // GG 2026-11-06: say which series the cards measure, with its own latest price and day, so a
  // +Rs.367 is not read as a move of the (different) shop price in the headline.
  const basisEl = document.getElementById("cmp-basis-note");
  if (basisEl) {
    const heroKind = heroDisplayState(readings, lastForecast).kind;
    const note = comparisonBasisNote(hist, heroKind === "tanishq_live" || heroKind === "tanishq_last_only");
    basisEl.textContent = note;
    basisEl.hidden = !note;
  }

  section.hidden = false;
}

// ─── TODAY'S READ ────────────────────────────────────────────────────────────
// Was previously the Groq-generated commentary.json blurb, which — per audit —
// only restated numbers already shown elsewhere on the page (price, 24K/18K)
// rather than telling the buyer anything they could act on. Replaced with a
// deterministic sentence composed client-side from signals already computed
// for the good-price card below (computeGoodPriceSignals/computeTrendResidual30d)
// — same inputs, same trust surface, no LLM call, and no risk of duplicating
// content the good-price card states more precisely a few lines down. Purely
// qualitative (no ₹/% figures) so it reads as a plain-language headline for
// the numbers that follow, not a repeat of them. Descriptive only — never
// implies a future direction (DARK gate, same as computeVerdict/driver context).
//
// commentary.json / the Groq generation step this replaces is now unused by the
// frontend — left in place rather than deleted here since retiring the pipeline
// step itself is out of this session's scope (layout/copy only, no ml/ changes).
// True when the last RECENT_DAYS daily prices still trend down (Theil-Sen slope at or below
// -FLAT_SLOPE_INR_PER_DAY); false on too few days.
const RECENT_DAYS = 5;
function recentWeekFalling(rows) {
  const daily = dedupeByISTDay(rows ?? []).slice(-RECENT_DAYS);
  if (daily.length < RECENT_DAYS) return false;
  const { slope } = theilSenFit(daily.map((r, i) => ({ x: i, y: r["22k"] })));
  return slope <= -FLAT_SLOPE_INR_PER_DAY;
}

function composeTodaysRead(readings) {
  const rows = historyRows(readings).rows; // the chart's series, same as the signals below
  const signals = computeGoodPriceSignals(rows);
  if (!signals) {
    return t("readNoSignals");
  }

  const isCheap = signals.verdictType === "cheap" || signals.verdictType === "below-mid";
  const isHigh  = signals.verdictType === "high";
  const trend   = computeTrendResidual30d(rows, signals.percentile30d);

  if (!trend) {
    if (isCheap) return t("readNoTrendCheap");
    if (isHigh)  return t("readNoTrendHigh");
    return t("readNoTrendMid");
  }

  const { trendState, residZ } = trend;
  // "Still sliding" also needs the last week to be falling. A one-off step down inside the
  // 30-day window (2026-09-28: -Rs.330, then flat at 13,685-13,755 for five days) tilts the
  // 30-day line and leaves today below it, which read as "still sliding" on a flat week.
  if (isCheap && trendState === "falling" && residZ < STILL_FALLING_Z && recentWeekFalling(rows)) {
    return t("readCheapStillFalling");
  }
  if (isCheap) {
    return t("readCheapSteadying");
  }
  if (isHigh && trendState === "rising") {
    return t("readHighRising");
  }
  if (isHigh) {
    return t("readHighSlowed");
  }
  if (trendState === "falling") {
    return t("readFalling");
  }
  if (trendState === "rising") {
    return t("readRising");
  }
  return t("readFlat");
}

function renderTodaysRead(readings) {
  const textEl = document.getElementById("commentary-text");
  const metaEl = document.getElementById("commentary-meta");
  if (!textEl) return;

  const skelEl = document.getElementById("commentary-skeleton");
  if (skelEl) skelEl.hidden = true;
  textEl.hidden = false;
  // No separate staleness concept — this is computed fresh from the same
  // readings/forecast every render, unlike the old LLM blurb it replaced.
  if (metaEl) metaEl.hidden = true;

  textEl.textContent = composeTodaysRead(readings);
}

function renderModelSignal(fc, readings, bt, coverage, drift) {
  const section = document.getElementById("model-signal-section");
  if (!section) return;

  const skelEl = document.getElementById("model-signal-skeleton");
  if (skelEl) skelEl.hidden = true;

  const histRows = historyRows(readings).rows; // multi-day history: the chart's series (GG 3d)
  const signals = computeGoodPriceSignals(histRows);
  if (!signals) {
    section.hidden = true;
    return;
  }

  const hl = fc?.headline;
  const hasPI = hl && typeof hl.lower === "number" && typeof hl.upper === "number";

  // Tomorrow's likely range, plain language — the actual next-trading-day conformal
  // band (same source as methodology's "Next trading day range" — hl.lower/upper,
  // with the same fc.lower/upper fallback for older cached shapes). Previously this
  // number only existed inside the collapsed methodology accordion as "80% range:
  // ₹X – ₹Y", which is exactly the kind of ML-reader framing a regular buyer has no
  // use for; the number itself (what to expect tomorrow) is the single most
  // actionable thing the forecast produces, so it belongs in the default view.
  // "next trading day" (not "tomorrow") stays accurate across weekends/holidays —
  // methodology's own heading uses the same phrase for the same reason.
  const rangeLower = hl?.lower ?? fc?.lower;
  const rangeUpper = hl?.upper ?? fc?.upper;
  const hasRange = typeof rangeLower === "number" && typeof rangeUpper === "number";
  // XSS-safe: fmtINR() wraps numbers only.
  const tomorrowRangeHtml = hasRange
    ? `<p class="good-price-tomorrow">${t("goodPriceTomorrow", { low: fmtINR(rangeLower), high: fmtINR(rangeUpper) })}</p>`
    : "";

  // Next move up or down (ADR 064, GG 2026-10-02). Shown only when inference says so:
  // next_fix.direction.show is true only while the next-fix model is active, its own
  // out-of-sample record passes the direction gate, and GG's promotion record exists.
  const nf = fc?.next_fix;
  // On or off: i18n.js directionSignalState, the one answer how-we-know.html uses too (it also
  // hides claims older than CLAIM_MAX_AGE_DAYS: next_fix's figures are as old as forecast.json).
  const nfOn = nf?.active === true && hasRange && isMeasurementFresh(fc?.predicted_at, Date.now());
  let directionHtml = "";
  if (hasRange && directionSignalState(fc, Date.now()).on) {
    const pct = Math.round(nf.direction.probability * 100);
    const side = nf.direction.side;
    const key = side === "up" ? "directionUp" : side === "down" ? "directionDown" : "directionUnclear";
    // No track-record sentence here: nf.track_record is a walk-forward re-run on past days, not
    // calls made live, and must not be worded as "our calls". A live record may be shown only once
    // real forward calls exist (computed, never hand-typed).
    // XSS-safe: t() catalogue literals with integer params only.
    directionHtml = `<p class="good-price-direction" data-side="${side === "up" || side === "down" ? side : "unclear"}">${t(key, { pct })}</p>`
      + `<p class="good-price-direction-why">${t("directionWhy")}</p>`;
  }

  // Reliability — plain-language promotion of coverage_metrics.json (empirical
  // hit-rate of the range stated above) + drift_metrics.json (recent vs historical
  // error), previously buried inside the collapsed methodology accordion
  // (methAccurateP2/methDriftHeading). Only rendered alongside the range statement
  // it's actually validating (hasRange) — a reliability claim with nothing to
  // anchor it to reads as a floating, unverifiable assertion. U2 (2026-09-23):
  // reliabilityCoverage now renders a floored "N times out of 10" phrase
  // (i18n.js's fractionOutOf10Phrase) instead of the raw percentage+n -- the
  // exact percentage and sample size aren't lost, they're on how-we-know.html
  // (methAccurateP2CoveragePct, same coverage_metrics.json). computeAccuracyDrift()
  // is shared with how-we-know.js's own drift section so the two never disagree
  // on the same underlying numbers.
  let reliabilityHtml = "";
  if (hasRange) {
    // G4 (2026-09-25): coverage_metrics.json is re-scored weekly (weekly-backtest.yml);
    // a coverage figure more than CLAIM_MAX_AGE_DAYS old is hidden the same way a
    // missing one already was -- reliabilityUnknown covers both cases identically,
    // there's no separate "stale" wording (rule 98a: fail closed, never a stale
    // number asserted as current).
    const hasCoverage = coverage && typeof coverage.coverage === "number" && coverage.n > 0
      && isMeasurementFresh(coverage.generated_at_utc, Date.now());
    // While next_fix sets the range, quote the MEASURED live record of that range ("held on k of n
    // days it was shown live", GG 2026-12-06), or nothing: never an implied 80%, never a re-run's
    // rate, never the old flat-hold band's history (a different range).
    const live = nfOn ? liveRangeRecord(nf) : null;
    const coverageNote = nfOn
      ? (live ? t("reliabilityCoverageLive", live) : t("reliabilityUnknown"))
      : hasCoverage
      ? t("reliabilityCoverage", { pct: Math.round(coverage.coverage * 100), n: coverage.n })
      : t("reliabilityUnknown");

    // Page audit (2026-10-09): the "recent accuracy has stayed in line with the historical average"
    // sentence compared a short-lag miss with a 5-day-ahead backtest error, so it could not fail.
    // Removed; the tested hit rate above is the claim.
    const driftNote = "";

    // XSS-safe: coverageNote/driftNote are t() catalogue literals only.
    reliabilityHtml = `
      <div class="outlook-reliability">
        <p class="outlook-reliability-note">${coverageNote}${driftNote ? ` ${driftNote}` : ""}</p>
      </div>
    `;
  }

  // Volatility context — the MEASURED typical 5-day move (vol_context.typical_move_5d:
  // median absolute 5-calendar-day change over the past 30 days, ml/volatility.py).
  // Magnitude only, no direction (ADR 005). Until 2026-09-25 this showed
  // vol_context.half_width -- one standard deviation, floored -- which the sentence
  // "about ±Rs.X over 5 days" presented as a typical move, overstating it ~1.9x;
  // the degraded branch showed an 80% interval half-width, larger still. No
  // measured figure (degraded estimate, too few pairs, or a cached forecast.json
  // predating the field) -> no note at all, never a stand-in number.
  let volatilityHtml = "";
  if (hasPI) {
    const volCtx = hl.vol_context;
    let volNote = "";
    if (volCtx && typeof volCtx.typical_move_5d === "number" && !volCtx.is_degraded) {
      const Z = Math.round(volCtx.typical_move_5d / 10) * 10;
      const regime = volCtx.regime;
      if (regime === "elevated") {
        volNote = t("volNoteElevated", { z: fmtINR(Z) });
      } else if (regime === "calm") {
        volNote = t("volNoteCalm", { z: fmtINR(Z) });
      } else if (regime === "normal") {
        volNote = t("volNoteNormal", { z: fmtINR(Z) });
      } else {
        // regime absent/unrecognized -- do NOT default to "normal", that's a claim
        // about current behaviour we don't actually have. Magnitude-only copy.
        volNote = t("volNoteFallback", { z: fmtINR(Z) });
      }
    }

    // Typical weekly movement — deliberately in the SAME card as the 5-day note
    // above rather than its own separate bordered block, so the two read as one
    // "how much does this move" cluster with two different timeframes, not two
    // unrelated stats competing for attention. See computeWeeklyMovement()'s own
    // comment for exactly how it differs from the 5-day note (90-day median of
    // 7-day changes vs 30-day median of 5-day changes).

    // XSS-safe: fmtINR() wraps numbers only; volNote/weeklyMovement.note are t()-built strings.
    volatilityHtml = `
      <div class="outlook-volatility">
        ${volNote ? `<p class="outlook-volatility-note">${volNote}</p>` : ""}
      </div>
    `;
  }

  // XSS-safe: verdictLead/proofLine/dataSuffNote/supportLine1/supportLine2/divergenceNote/
  // bandPos90d.note/trendResidual.note/supportDistance90d.note are hardcoded string
  // literals or fmtINR(number) from computeGoodPriceSignals/computeBandPos90d/
  // computeTrendResidual30d/computeSupportDistance90d — no external data.
  // tomorrowRangeHtml/reliabilityHtml/volatilityHtml built above, same
  // fmtINR(number)/t()-literal-only rule.
  document.getElementById("model-signal-body").innerHTML = `
    <div class="outlook-card">
      <p class="good-price-verdict good-price-verdict--${signals.verdictType}">${signals.verdictLead}</p>
      <p class="good-price-proof">${signals.proofLine}</p>
      ${tomorrowRangeHtml}
      ${directionHtml}
      ${reliabilityHtml}
      ${volatilityHtml}
    </div>
  `;

  section.hidden = false;
}

// ─── DRIVER CONTEXT (Φ14-2) ──────────────────────────────────────────────────
// Renders honest attribution of recent gold moves. PAST-TENSE ONLY — describes what
// already happened, never implies a future direction (ADR 005 + Φ14 spec).
//
// Three driver-state branches (30d):
//   1. A driver moved > DRIVER_THRESHOLD_PCT → state it + mechanism sentence
//   2. Both drivers muted but premium moved → "local factors" copy (humble about why)
//   3. Everything flat → "stable" copy
//
// Attribution headline (7d) shown only when attribution_valid=true.
// Degrades visibly: section hidden when macro not fresh or driver_context absent (norm #8).

const _DC_DRIVER_THRESHOLD_PCT  = 2.0;  // mechanism sentence fires at >2% (clearly noticeable)
const _DC_PREMIUM_THRESHOLD_PCT = 1.0;  // "premium moved" at >1% log-space %

// Weekly headline (Rs/g, already rounded the way the page shows them). Each part is worded by
// its own sign -- gold and the rupee can push in opposite directions, and the week's total can go
// against either part -- so the page never says "the rupee added back" when it took money off.
// A part within +/-_DC_PART_FLAT_RS is "roughly flat". Returns "" for a total that rounds to 0
// (nothing to explain; ml/drivers.py already withholds the split in that case).
const _DC_PART_FLAT_RS = 10;
function driverHeadlineText(total, goldPt, inrPt) {
  if (total === 0) return "";
  const absTotal = fmtINR(Math.abs(total));
  const goldAbs = Math.abs(goldPt);
  const inrAbs = Math.abs(inrPt);
  if (goldAbs <= _DC_PART_FLAT_RS && inrAbs <= _DC_PART_FLAT_RS) {
    return t(total > 0 ? "driverUpMixed" : "driverDownMixed", { total: absTotal });
  }
  const gold = goldAbs <= _DC_PART_FLAT_RS
    ? t("driverPartGoldFlat")
    : t(goldPt > 0 ? "driverPartGoldAdded" : "driverPartGoldTookOff", { gold: fmtINR(goldAbs) });
  const inr = inrAbs <= _DC_PART_FLAT_RS
    ? t("driverPartRupeeFlat")
    : t(inrPt > 0 ? "driverPartRupeeAdded" : "driverPartRupeeTookOff", { inr: fmtINR(inrAbs) });
  const lead = t(total > 0 ? "driverWeekUp" : "driverWeekDown", { total: absTotal });
  // The bigger part is named first
  const [first, second] = inrAbs > goldAbs ? [inr, gold] : [gold, inr];
  return t("driverHeadline", { lead, first, second });
}

function renderDriverContext(fc) {
  const section = document.getElementById("driver-context-section");
  const body    = document.getElementById("driver-context-body");
  const skelEl  = document.getElementById("driver-context-skeleton");
  if (!section || !body) return;

  const dc = fc?.driver_context;

  if (!dc || !dc.macro_fresh) {
    section.hidden = true;
    return;
  }

  const w7  = dc.windows?.["7d"];
  const w30 = dc.windows?.["30d"];
  const ds  = dc.driver_state;

  // ds.usd_inr_30d_pct_change / gold_usd_30d_pct_change are built together as
  // one atomic dict in ml/drivers.py -- either both are real numbers or ds
  // itself is None. Checking the sub-fields explicitly (rather than `?? 0`
  // on each) means a future schema change that decouples them fails closed
  // (section hidden) instead of silently asserting "0% change" -- a specific,
  // false claim -- for a driver whose real value is simply missing.
  if (!ds || typeof ds.usd_inr_30d_pct_change !== "number" || typeof ds.gold_usd_30d_pct_change !== "number") {
    section.hidden = true;
    return;
  }

  const inrPct   = ds.usd_inr_30d_pct_change;
  const goldPct  = ds.gold_usd_30d_pct_change;
  // delta_pct_premium is explicitly `null` in ml/drivers.py's degraded/
  // insufficient-data window dict -- a real, reachable "we don't know" state,
  // not just a schema-drift edge case. Coalescing it to 0 would silently
  // assert "premium flat" when it's actually unmeasured (see premAvailable
  // below, which keeps that distinction through to branch 3).
  const premAvailable = w30 && typeof w30.delta_pct_premium === "number";
  const premPct30 = premAvailable ? w30.delta_pct_premium : 0;

  const inrMoved  = Math.abs(inrPct)   > _DC_DRIVER_THRESHOLD_PCT;
  const goldMoved = Math.abs(goldPct)  > _DC_DRIVER_THRESHOLD_PCT;
  const premMoved = premAvailable && Math.abs(premPct30) > _DC_PREMIUM_THRESHOLD_PCT;

  // --- Attribution headline (7d) — only when attribution_valid ---
  // ml/drivers.py sets total_move_rs_per_g/gold_usd_contrib_rs_per_g/
  // usdinr_contrib_rs_per_g together in one block (all-or-nothing), but that's
  // an implementation detail of one Python function, not a schema contract --
  // checking all three explicitly here means a future refactor that breaks
  // that coupling fails closed (no headline) instead of `?? 0` silently
  // asserting "zero contribution" for a driver whose split just isn't known.
  let headlineHtml = "";
  if (
    w7?.attribution_valid &&
    typeof w7?.total_move_rs_per_g === "number" &&
    typeof w7?.usdinr_contrib_rs_per_g === "number" &&
    typeof w7?.gold_usd_contrib_rs_per_g === "number"
  ) {
    const headline = driverHeadlineText(
      Math.round(w7.total_move_rs_per_g),
      Math.round(w7.gold_usd_contrib_rs_per_g),
      Math.round(w7.usdinr_contrib_rs_per_g),
    );
    // XSS-safe: headline built from fmtINR(number) and catalogue string literals only
    if (headline) headlineHtml = `<p class="driver-headline">${headline}</p>`;
  }

  // --- Driver-state supporting (30d, three-branch) ---
  let driverStateText;
  if (inrMoved || goldMoved) {
    // Branch 1: at least one driver moved > 2%
    const parts = [];
    if (inrMoved) {
      const mechanism = inrPct > 0 ? t("driverMechanismWeaker") : t("driverMechanismStronger");
      const key = inrPct > 0 ? "driverRupeeWeakened" : "driverRupeeStrengthened";
      parts.push(t(key, { pct: Math.abs(inrPct).toFixed(1), mechanism }));
    }
    if (goldMoved) {
      const key = goldPct > 0 ? "driverGoldUp" : "driverGoldDown";
      parts.push(t(key, { pct: Math.abs(goldPct).toFixed(1) }));
    }
    driverStateText = parts.join(" ");
  } else if (premMoved) {
    // Branch 2: premium-dominated — both drivers muted (<2%), premium moved (>1%)
    driverStateText = t("driverPremiumDominated");
  } else if (!premAvailable) {
    // Branch 3a: drivers muted AND premium window itself unmeasured -- do NOT
    // claim "everything flat" (driverAllFlat) when one input to that claim is
    // actually unknown, not confirmed-small.
    driverStateText = t("driverStateUnavailable");
  } else {
    // Branch 3b: everything genuinely flat (premium was measured and small too)
    driverStateText = t("driverAllFlat");
  }

  // XSS-safe: driverStateText is a catalogue literal or toFixed(1) on a number
  body.innerHTML = `
    <div class="driver-context-card">
      ${headlineHtml}
      <p class="driver-state">${driverStateText}</p>
    </div>
  `;

  if (skelEl) skelEl.hidden = true;
  section.hidden = false;
}

// Φ8C' / Ψ3C.3: persistent tap-to-reveal price callout drawn via Chart.js afterDraw.
const CALLOUT_PLUGIN = {
  id: "phi8cCallout",
  afterDraw(ch) {
    if (chartPinnedIndex === null) return;
    const meta = ch.getDatasetMeta(0);
    const dp   = meta.data[chartPinnedIndex];
    if (!dp) return;
    const { ctx, chartArea } = ch;
    const x = dp.x;
    const label = ch.data.labels[chartPinnedIndex] || "";
    // Trend-chart points are {x: ms, y: price} (time axis); other charts may pass bare numbers.
    const pt    = ch.data.datasets[0].data[chartPinnedIndex];
    const value = typeof pt === "object" && pt !== null ? pt.y : pt;
    ctx.save();
    ctx.strokeStyle = "rgba(224,155,46,0.50)";
    ctx.lineWidth   = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.font = "bold 13px DM Sans, system-ui, sans-serif";
    const valueText = `${chartIsEstimate ? "≈ " : ""}₹${fmtINR(value)}`;
    const pw = ctx.measureText(valueText).width;
    ctx.font = "11px DM Sans, system-ui, sans-serif";
    const dw = ctx.measureText(label).width;
    const bW = Math.max(pw, dw) + 24;
    const bH = 40;
    const bR = 7;
    let bx = x - bW / 2;
    bx = Math.max(chartArea.left, Math.min(bx, chartArea.right - bW));
    const by = chartArea.top + 4;
    ctx.beginPath();
    ctx.moveTo(bx + bR, by);
    ctx.lineTo(bx + bW - bR, by);
    ctx.quadraticCurveTo(bx + bW, by, bx + bW, by + bR);
    ctx.lineTo(bx + bW, by + bH - bR);
    ctx.quadraticCurveTo(bx + bW, by + bH, bx + bW - bR, by + bH);
    ctx.lineTo(bx + bR, by + bH);
    ctx.quadraticCurveTo(bx, by + bH, bx, by + bH - bR);
    ctx.lineTo(bx, by + bR);
    ctx.quadraticCurveTo(bx, by, bx + bR, by);
    ctx.closePath();
    ctx.fillStyle   = "#241E16";
    ctx.fill();
    ctx.strokeStyle = "#E09B2E";
    ctx.lineWidth   = 1;
    ctx.stroke();
    ctx.fillStyle   = "#E09B2E";
    ctx.font        = "bold 13px DM Sans, system-ui, sans-serif";
    ctx.textAlign   = "center";
    ctx.textBaseline = "alphabetic";
    ctx.fillText(`₹${fmtINR(value)}`, bx + bW / 2, by + 16);
    ctx.fillStyle = "#9A9282";
    ctx.font      = "11px DM Sans, system-ui, sans-serif";
    ctx.fillText(label, bx + bW / 2, by + 31);
    ctx.restore();
  },
};

// Chart.js colors read from CSS custom properties (not hardcoded hex) so both
// charts adapt to light/dark automatically instead of being permanently
// dark-tuned -- gridColor/axisColor previously stayed the same hex in light
// mode, where they were tuned for contrast against --ink, not --surface's
// light-mode white. Tooltip backgrounds intentionally stay a fixed dark
// literal below (not tokenized) -- a dark floating overlay reads fine
// against either page theme, same convention Chart.js tooltips use by
// default, so there's no legibility gap there to fix.
function getChartColors() {
  const s = getComputedStyle(document.documentElement);
  const get = (name, fallback) => (s.getPropertyValue(name) || fallback).trim();
  return {
    gold: get("--gold", "#E09B2E"),
    axis: get("--cream-mute", "#9A9282"),
    grid: get("--line", "#3A3028"),
  };
}

function hexToRgba(hex, alpha) {
  const h    = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const n    = parseInt(full, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

// GG 4c (2026-09-25): which series the trend chart plots. Pure.
//   1. data/ibja_derived_prices.json (>= 2 valid rows): our IBJA-based estimate -> estimate.
//   2. prices.json is itself IBJA-derived (retailer takedown, ADR 059) -> estimate.
//   3. fallback (derived file missing/unreadable): the real Tanishq rows only, labelled as
//      Tanishq's listed rate. The two series are NEVER mixed in one line: a Tanishq
//      reading next to the derived estimate reads as a false price move (E1 preview, "+Rs.24").
function chartSeries(readings, derived) {
  const valid = Array.isArray(derived)
    ? derived.filter(r => r && typeof r.timestamp === "string" && typeof r["22k"] === "number" && Number.isFinite(r["22k"]))
    : [];
  if (valid.length >= 2) return { rows: valid, estimate: true };
  const latest = readings.length ? readings[readings.length - 1] : null;
  if (isDerivedReading(latest)) return { rows: readings.filter(isDerivedReading), estimate: true };
  return { rows: readings.filter(r => !isDerivedReading(r)), estimate: false };
}

// ── Long-term view (flag long_history, OFF) ─────────────────────────────────────────────────
// The flag guard never throws: flags.js is a separate script, and a missing isFeatureOn must read
// as OFF, not break the chart.
function longHistoryOn() {
  return typeof isFeatureOn === "function" && isFeatureOn("long_history");
}

// The monthly dots of data/long_history_monthly.json as chart points in the chosen karat: only
// samples strictly before the daily series starts (never overlapping it), only well-formed ones,
// oldest first. Pure. Each point: { x: ms, y: price, n, min, max, month }. A malformed document
// yields [] (the view then simply is not shown).
function longHistoryDots(doc, firstDailyMs, karat = currentKarat) {
  const samples = doc && Array.isArray(doc.samples) ? doc.samples : [];
  const out = [];
  for (const s of samples) {
    const x = s && typeof s.timestamp === "string" ? Date.parse(s.timestamp) : NaN;
    if (!Number.isFinite(x) || x >= firstDailyMs) continue;
    if (!Number.isFinite(s["22k"]) || !Number.isInteger(s.n) || s.n < 1) continue;
    const at = (v) => karatValue({ "22k": v }, karat);
    out.push({ x, y: at(s["22k"]), n: s.n, min: at(s.min), max: at(s.max), month: String(s.month ?? "") });
  }
  return out.sort((a, b) => a.x - b.x);
}

// "Mar 2023" / "मार्च 2023" for a dot's month, in the page language (UTC: the dot is placed mid-month).
function fmtMonthYear(ms) {
  const locale = currentLang === "hi" ? "hi-IN" : "en-IN";
  return new Intl.DateTimeFormat(locale, {
    timeZone: "UTC", month: "short", year: "numeric", numberingSystem: "latn",
  }).format(new Date(ms));
}

// GG 3d (2026-09-26): every multi-day history reader -- the hero verdict and sparkline, the
// comparison cards, the history table and the good-price signals -- takes its rows from the same
// series the trend chart plots (chartSeries above). Two reasons: they keep working once #2075
// shortens prices.json to the rows "today's change" needs, and a Tanishq reading is never
// compared against the IBJA-based estimate inside one number. Today's price, today's change and
// the freshness label stay on prices.json. Pure apart from reading derivedSeries.
function historyRows(readings) {
  return chartSeries(readings ?? [], derivedSeries);
}

// Karat shown in the trend chart and history (2026-09-29): 22K, 24K or 18K, remembered per device.
// Tanishq's 24K and 18K rates are its 22K rate x 24/22 and x 18/22 (all 726 readings in
// prices.json, within rounding), so estimate rows -- which carry 22K only -- use the same ratio.
const KARATS = [22, 24, 18];
let currentKarat = (() => {
  try {
    const k = parseInt(localStorage.getItem("karat"), 10);
    return KARATS.includes(k) ? k : 22;
  } catch { return 22; }
})();
function karatValue(r, k = currentKarat) {
  const v22 = r?.["22k"];
  if (k === 22) return v22;
  const own = r?.[`${k}k`];
  if (typeof own === "number") return own;
  return typeof v22 === "number" ? Math.round((v22 * k) / 22) : undefined;
}
function setKarat(k) {
  if (!KARATS.includes(k)) return;
  currentKarat = k;
  try { localStorage.setItem("karat", String(k)); } catch {}
  document.querySelectorAll(".karat-toggle button").forEach((b) => {
    const on = Number(b.dataset.karat) === k;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
  if (allReadings.length) {
    renderChart(allReadings, currentRange);
    renderHistory(allReadings);
  }
}
function bindKaratToggles() {
  document.querySelectorAll(".karat-toggle button").forEach((b) => {
    b.addEventListener("click", () => setKarat(Number(b.dataset.karat)));
  });
  setKarat(currentKarat);
}
function sourceNoteText(estimate) {
  return `${t("perGram")} · ${t(estimate ? "chartNoteEstimate" : "chartNoteTanishq")}`;
}

// Chart.js comes from a third-party CDN (index.html). If that request fails -- blocked, offline,
// a CDN outage -- `Chart` is undefined and `new Chart(...)` throws. Before this guard that throw
// escaped renderChart(), which init() calls BEFORE renderHero(), so one CDN failure left the
// hero on its loading skeleton for the whole page (the render-smoke failure of 2026-09-21).
// Missing chart = hide the chart, keep every other card.
function chartLibAvailable() {
  return typeof Chart !== "undefined";
}

// Chart.js is an async <script> (index.html), so app.js can start -- and render the price -- before
// it arrives. When it does arrive, its onload calls this so the charts appear late instead of
// never. Before Chart.js arrives renderChart() hides the chart; before data arrives there is
// nothing to draw and the normal first render will find Chart.js already defined.
window.__onChartReady = function () {
  if (allReadings.length) renderChart(allReadings, currentRange);
  if (lastBacktest) renderForecastVsActual(lastBacktest);
  renderSilver();
};

function renderChart(readings, range) {
  chartPinnedIndex = null;

  const chartWrap = document.getElementById("chart")?.parentElement;
  if (!chartLibAvailable()) {
    if (chartWrap) chartWrap.hidden = true;
    return;
  }
  if (chartWrap) chartWrap.hidden = false;

  const series = chartSeries(readings, derivedSeries);
  chartIsEstimate = series.estimate;
  const noteEl = document.getElementById("chart-source-note");
  if (noteEl) {
    noteEl.textContent = sourceNoteText(series.estimate);
    noteEl.hidden = false;
  }

  let filtered = series.rows;
  if (range !== "all") {
    const cutoff = Date.now() - parseInt(range, 10) * 86400 * 1000;
    filtered     = series.rows.filter(r => new Date(r.timestamp).getTime() >= cutoff);
  }

  // One point per IST calendar day (latest reading wins) — same rule history uses.
  // Connects real daily prices with a clean straight line; no stepped plateaus,
  // no fill, no doubled boundary dots. Matches the clean daily-line look of Tanishq.
  const chartPts = dedupeByISTDay(filtered);
  // GG P0 2026-11-05: the x-axis is time, not one slot per row. On a slot-per-row axis a
  // three-month gap in the series sat one slot wide and looked like a one-day jump. labels are
  // the full dates (with year) for the tooltip and the tap callout only.
  const labels   = chartPts.map(r => fmtDateShort(r.timestamp, true));
  const data22   = chartPts.map(r => karatValue(r));
  const points   = chartPts.map((r, i) => ({ x: Date.parse(r.timestamp), y: data22[i] }));
  const lastIdx  = data22.length - 1;

  // Long-term view (flag long_history, OFF): on "All", the estimate series only, add the monthly
  // samples that precede the daily series as unjoined dots. Flag off or any other range: no dots,
  // and every option below is exactly what it was.
  const dots = (longHistoryOn() && range === "all" && series.estimate && points.length)
    ? longHistoryDots(longHistory, points[0].x, currentKarat) : [];
  const tickYear = spansYears([...chartPts.map(r => r.timestamp), ...dots.map(d => d.x)]);
  const lhNote = document.getElementById("chart-long-history-note");
  if (lhNote) {
    const total = longHistory && Number.isInteger(longHistory.months_total) ? longHistory.months_total : 0;
    const have  = longHistory && Number.isInteger(longHistory.months_with_data) ? longHistory.months_with_data : 0;
    lhNote.textContent = dots.length ? t("longHistoryNote", { without: Math.max(total - have, 0), total }) : "";
    lhNote.hidden = !dots.length;
  }

  const colors    = getChartColors();
  const goldLine  = colors.gold;
  const axisColor = colors.axis;
  const gridColor = colors.grid;
  const ctx       = document.getElementById("chart");

  if (chart) chart.destroy();

  chart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: t(series.estimate ? "chartEstimateLabel" : "chart22kLabel", { k: currentKarat }),
        data: points,
        borderColor: goldLine,
        // Gradient fill under the line (gold fading to transparent) instead
        // of a flat/no fill -- Chart.js calls this per-render since chartArea
        // isn't known until the canvas has a layout pass.
        backgroundColor: (context) => {
          const { ctx: c, chartArea } = context.chart;
          if (!chartArea) return "transparent";
          const gradient = c.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
          gradient.addColorStop(0, hexToRgba(goldLine, 0.22));
          gradient.addColorStop(1, hexToRgba(goldLine, 0));
          return gradient;
        },
        fill: true,
        borderWidth: 1.5,
        // Only the latest point gets a visible marker -- a "you are here"
        // emphasis, not a dot on every day (which would look busy on a
        // 30-90 point line).
        pointRadius: data22.map((_, i) => (i === lastIdx ? 4 : 0)),
        pointHoverRadius: 4,
        pointBackgroundColor: goldLine,
        pointBorderWidth: 0,
        tension: 0,
        spanGaps: CHART_MAX_JOIN_MS, // a number: points further apart than this are not joined
      }, ...(dots.length ? [{
        // Monthly samples: hollow dots, never joined (showLine false), no fill. Dataset index 1, so
        // the tap callout (dataset 0) and everything keyed to it is untouched.
        label: t("longHistoryLabel"),
        data: dots,
        showLine: false,
        borderColor: goldLine,
        backgroundColor: "transparent",
        pointStyle: "circle",
        pointRadius: 3.5,
        pointHoverRadius: 5,
        pointBorderWidth: 1.5,
        pointBackgroundColor: "transparent",
        pointBorderColor: goldLine,
      }] : [])],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      // "index" pairs points of one dataset by position; with a second, shorter dataset on the same
      // time axis the nearest point in x is the meaningful one.
      interaction: dots.length ? { mode: "nearest", axis: "x", intersect: false } : { mode: "index", intersect: false },
      onClick: (event, elements) => {
        const el = elements.find((e) => e.datasetIndex === 0); // the callout belongs to the daily line
        if (el) {
          const idx = el.index;
          chartPinnedIndex = (chartPinnedIndex === idx) ? null : idx;
        } else {
          chartPinnedIndex = null;
        }
        chart.update("none");
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          // Fixed dark literal, not gridColor -- the tooltip bg below is also
          // a fixed dark literal by design (see getChartColors' comment), so
          // its border shouldn't flip to a light-mode token and mismatch it.
          backgroundColor: "#241E16",
          borderColor: "#3A3028",
          borderWidth: 1,
          titleColor: axisColor,
          bodyColor: "#F5EDE0",
          padding: 12,
          callbacks: {
            title: (items) => {
              if (!items.length) return "";
              const it = items[0];
              return it.datasetIndex === 1 && dots[it.dataIndex]
                ? fmtMonthYear(dots[it.dataIndex].x) : labels[it.dataIndex];
            },
            label: (c) => {
              const d = c.datasetIndex === 1 ? dots[c.dataIndex] : null;
              if (d) {
                return t("longHistoryTooltip", { value: fmtINR(d.y), n: d.n, min: fmtINR(d.min), max: fmtINR(d.max), k: currentKarat });
              }
              return t(series.estimate ? "chartEstimateTooltip" : "chart22kTooltip", { value: fmtINR(c.parsed.y), k: currentKarat });
            },
          },
        },
        phi8cCallout: {},
      },
      scales: {
        x: {
          type:   "linear",
          min:    points.length ? Math.min(points[0].x, ...(dots.length ? [dots[0].x] : [])) : undefined,
          max:    points.length ? points[lastIdx].x : undefined,
          ticks:  {
            color: axisColor, maxTicksLimit: 5, autoSkip: true, font: { family: "DM Sans", size: 11 },
            callback: (v) => chartTickLabel(v, tickYear),
          },
          grid:   { color: "transparent" },
          border: { color: gridColor },
        },
        y: {
          // Quiet gridlines -- half the token's own opacity so they read as
          // a faint reference, not a ruled grid competing with the line.
          ticks:  { color: axisColor, font: { family: "DM Sans", size: 11 }, callback: (v) => "₹" + fmtINR(v) },
          grid:   { color: hexToRgba(gridColor, 0.5) },
          border: { display: false },
        },
      },
    },
    plugins: [CALLOUT_PLUGIN],
  });
}

function renderHistory(readings) {
  const tbody    = document.getElementById("history-body");
  const cardList = document.getElementById("history-cards");
  const showBtn  = document.getElementById("history-show-all");
  const skelEl   = document.getElementById("history-skeleton");

  if (skelEl) skelEl.hidden = true;

  // Multi-day history: the chart's series (historyRows), shown for the chosen karat.
  const hist = historyRows(readings);
  readings = hist.rows;
  const thPrice = document.getElementById("history-th-price");
  if (thPrice) thPrice.textContent = `${currentKarat}K`;
  const histNoteEl = document.getElementById("history-source-note");
  if (histNoteEl) {
    histNoteEl.textContent = sourceNoteText(hist.estimate);
    histNoteEl.hidden = readings.length === 0;
  }

  const EMPTY_TABLE = `<tr><td colspan="3" class="empty">${t("historyNoReadings")}</td></tr>`;
  const EMPTY_CARDS = `<li class="hcard-empty">${t("historyNoReadings")}</li>`;

  if (readings.length === 0) {
    tbody.innerHTML    = EMPTY_TABLE;
    cardList.innerHTML = EMPTY_CARDS;
    if (showBtn) showBtn.hidden = true;
    return;
  }

  const allGroups = dedupReadings([...readings].reverse());
  const groups    = allGroups.slice(0, 50);
  // Year on every date once the shown rows span two calendar years (GG P0 2026-11-05).
  const withYear  = spansYears(groups.flatMap(g => [g.reading.timestamp, g.endTimestamp]));
  const fmtDay    = (iso) => fmtDateShort(iso, withYear);

  // Shared truncation point for BOTH the desktop table and the mobile card
  // list -- one "Show N more" button drives both in lockstep (CSS decides
  // which is actually visible per viewport, see .history-table/.history-cards).
  // Previously only the card list truncated; the table rendered up to 50 rows
  // unconditionally, which is what made desktop History run ~8800px tall.
  const VISIBLE_GROUPS = 15;

  // ── Desktop table ────────────────────────────────────────────────────────────
  // XSS-safe: all interpolated values are numbers or date strings from prices.json.
  function buildTableHtml(count) {
    return groups.slice(0, count).map((g, i) => {
      const nextGroup = groups[i + 1];
      let deltaCell = `<span class="delta-flat">—</span>`;
      if (nextGroup) {
        const d = karatValue(g.reading) - karatValue(nextGroup.reading);
        if (d > 0)      deltaCell = `<span class="delta-up">↑ ₹${fmtINR(d)}</span>`;
        else if (d < 0) deltaCell = `<span class="delta-down">↓ ₹${fmtINR(Math.abs(d))}</span>`;
        else            deltaCell = `<span class="delta-flat">·</span>`;
      }
      // g.reading.timestamp = NEWEST reading in run; g.endTimestamp = OLDEST (first occurrence).
      let whenCell;
      if (g.count === 1) {
        whenCell = fmtDay(g.reading.timestamp);
      } else if (i === 0) {
        whenCell = t("historySince", { date: fmtDay(g.endTimestamp) });
      } else {
        whenCell = t("historyRange", { from: fmtDay(g.endTimestamp), to: fmtDay(g.reading.timestamp) });
      }
      return `<tr>
        <td>${whenCell}</td>
        <td class="num">${rupee(karatValue(g.reading))}</td>
        <td class="num">${deltaCell}</td>
      </tr>`;
    }).join("");
  }

  // ── Mobile card list (dedup-grouped) ─────────────────────────────────────────
  function buildCardsHtml(count) {
    // XSS-safe: all interpolated values are numbers or date strings from prices.json.
    return groups.slice(0, count).map((g, absIdx) => {
      const nextGroup = groups[absIdx + 1];
      let deltaHtml   = "";
      if (nextGroup) {
        const d = karatValue(g.reading) - karatValue(nextGroup.reading);
        if (d > 0)      deltaHtml = `<span class="hcard-delta hcard-delta--up">↑ ₹${fmtINR(d)}</span>`;
        else if (d < 0) deltaHtml = `<span class="hcard-delta hcard-delta--down">↓ ₹${fmtINR(Math.abs(d))}</span>`;
      }
      let timeLabel;
      if (g.count === 1) {
        timeLabel = fmtDay(g.reading.timestamp);
      } else if (absIdx === 0) {
        timeLabel = t("historySince", { date: fmtDay(g.endTimestamp) });
      } else {
        timeLabel = t("historyRangeCard", { from: fmtDay(g.endTimestamp), to: fmtDay(g.reading.timestamp) });
      }
      return `<li class="history-card">
        <span class="hcard-time">${timeLabel}</span>
        <span class="hcard-price">${rupee(karatValue(g.reading))}</span>
        ${deltaHtml}
      </li>`;
    }).join("");
  }

  tbody.innerHTML    = buildTableHtml(VISIBLE_GROUPS);
  cardList.innerHTML = buildCardsHtml(VISIBLE_GROUPS);

  const hiddenCount = Math.max(0, groups.length - VISIBLE_GROUPS);
  if (showBtn) {
    if (hiddenCount > 0) {
      showBtn.hidden = false;
      const moreLabel = t("historyShowMore", { n: hiddenCount });
      showBtn.textContent = moreLabel;
      let isExpanded = false;
      showBtn.onclick = () => {
        isExpanded = !isExpanded;
        const count = isExpanded ? groups.length : VISIBLE_GROUPS;
        tbody.innerHTML    = buildTableHtml(count);
        cardList.innerHTML = buildCardsHtml(count);
        showBtn.textContent = isExpanded ? t("historyShowLess") : moreLabel;
      };
    } else {
      showBtn.hidden = true;
    }
  }
}

function renderForecastVsActual(bt) {
  const section = document.getElementById("section-track-record");
  if (!section) return;
  // G4 (2026-09-25): this chart IS an accuracy claim -- "look how closely past
  // estimates tracked reality" -- sourced from the same weekly backtest.json run
  // as how-we-know.html's MAE/direction figures. A backtest.json more than
  // CLAIM_MAX_AGE_DAYS old (weekly-backtest.yml stopped running) must not keep
  // silently showing the same weeks-old folds as if they were current.
  const series = bt?.p3_past_errors?.rows;
  if (!Array.isArray(series) || !isMeasurementFresh(bt.backtest_run_at, Date.now())) { section.hidden = true; return; }

  // 2026-10-09 (item 3): the chart plots the error of the estimate this page actually shows (the next-rate
  // model, P3), not the older Chronos median, which is not shown anywhere. Each point is one past decision
  // day: the estimate minus the official rate that followed (shop-price scale, Rs/g), and whether that rate
  // landed inside the range the same model would have shown that day. The series is scores only (no price
  // levels, ADR 060) and comes from data/backtest.json's p3_past_errors. Missing or short: the section hides;
  // it never falls back to another model's numbers.
  const pts = series
    .filter(r => typeof r?.err === "number" && typeof r?.day === "string")
    .slice(-30)
    .map(r => ({
      label: fmtDateShort(r.day + "T00:00:00Z"),
      err: r.err,
      inRange: r.in_range === true ? true : r.in_range === false ? false : null,
      // fail closed (ml/live_monitor.py's rule): only retro === false is a day issued live
      live: r.retro === false,
    }));
  if (pts.length < 3) { section.hidden = true; return; }
  // B2 (2026-11-01): the caption's re-run/live split is counted from the days actually plotted.
  const nLive = pts.filter(p => p.live).length;
  const caption = section.querySelector(".track-record-caption");
  if (caption) caption.textContent = t("trackRecordCaption", { retro: pts.length - nLive, live: nLive });

  const labels  = pts.map(p => p.label);
  const errs    = pts.map(p => p.err);
  const inside  = pts.map(p => (p.inRange === true ? p.err : null));
  const outside = pts.map(p => (p.inRange === false ? p.err : null));
  // symmetric axis in steps of 200 so the zero line (no error) is always a tick
  const bound   = Math.max(200, Math.ceil(Math.max(...errs.map(Math.abs)) / 200) * 200);

  const colors    = getChartColors();
  const goldLine  = colors.gold;
  const axisColor = colors.axis;
  const gridColor = colors.grid;
  const ctx       = document.getElementById("track-record-chart");
  if (!ctx || !chartLibAvailable()) { section.hidden = true; return; }

  if (trackRecordChart) trackRecordChart.destroy();

  trackRecordChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          // the error line itself: no legend entry, no points (the two mark sets below carry them)
          label: "",
          data: errs,
          borderColor: hexToRgba(goldLine, 0.45),
          backgroundColor: "transparent",
          fill: false,
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0,
          spanGaps: true,
        },
        {
          label: t("chartErrInRange"),
          data: inside,
          showLine: false,
          borderColor: goldLine,
          backgroundColor: goldLine,
          pointRadius: 3.5,
          pointStyle: "circle",
        },
        {
          label: t("chartErrOutRange"),
          data: outside,
          showLine: false,
          borderColor: "#C8553D",
          backgroundColor: "transparent",
          borderWidth: 2,
          pointRadius: 4.5,
          pointStyle: "rectRot",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
          labels: {
            color: axisColor,
            font: { family: "DM Sans", size: 11 },
            usePointStyle: true,
            filter: (item) => item.text !== "",
          },
        },
        tooltip: {
          backgroundColor: "#241E16",
          borderColor: "#3A3028",
          borderWidth: 1,
          titleColor: axisColor,
          bodyColor: "#F5EDE0",
          padding: 12,
          filter: (item) => item.datasetIndex !== 0,
          callbacks: {
            label: (c) => {
              const v = c.parsed.y;
              const key = v > 0 ? "chartErrTooHigh" : v < 0 ? "chartErrTooLow" : "chartErrExact";
              return t(key, { value: fmtINR(Math.abs(v)), label: c.dataset.label });
            },
          },
        },
      },
      scales: {
        x: {
          ticks:  { color: axisColor, maxTicksLimit: 6, autoSkip: true, font: { family: "DM Sans", size: 11 } },
          grid:   { color: "transparent" },
          border: { color: gridColor },
        },
        y: {
          min: -bound,
          max: bound,
          ticks:  { color: axisColor, stepSize: bound / 2, font: { family: "DM Sans", size: 11 }, callback: v => (v > 0 ? "+" : v < 0 ? "-" : "") + "₹" + fmtINR(Math.abs(v)) },
          // the zero line (no error) is drawn stronger than the other grid lines
          grid:   { color: (g) => (g.tick && g.tick.value === 0 ? axisColor : hexToRgba(gridColor, 0.5)) },
          border: { display: false },
        },
      },
    },
  });

  section.hidden = false;
}

// U2 (2026-09-23, docs/PLAIN_LANGUAGE_AUDIT.md): replaces the old renderMethodology(),
// which built the FULL technical breakdown (verdict rule, next-day range with its
// p-value, direction-signal detail, drift stats -- all still ML-reader framing even
// though it was already tucked inside a collapsed accordion) directly into this same
// #methodology-body element. That full breakdown now lives on how-we-know.html,
// rendered by how-we-know.js/how-we-know-strings.js from the SAME data files (fc/bt/
// drift/coverage) -- see that file's own header comment for why it's a separate,
// deliberately duplicated render path rather than a shared function: app.js's init()
// IIFE assumes index.html's full DOM (hero, calculator, chart canvas, etc.) and isn't
// safe to load on a page that only has the accordion's content. This function keeps
// only what a buyer actually needs here: whether the estimate is currently on track,
// whether the direction signal is on, and a link to the full numbers.
function renderAccuracySummary(fc, drift) {
  const body = document.getElementById("methodology-body");
  if (!body) return;

  // Page audit (2026-10-09): the recent-vs-historical drift verdict is no longer stated (see the
  // reliability note above); no sentence here either.
  const driftSentence = "";

  // Never while the direction is shown (i18n.js directionSignalState, shared with how-we-know.html).
  // While the approved direction is off, say why, as how-we-know does: it is not "we don't guess".
  const dirState = directionSignalState(fc, Date.now());
  const offKey = dirState.record?.passed
    ? (dirState.hold ? "accSummaryDirectionHold" : "accSummaryDirectionPaused")
    : "accSummaryDirectionOff";
  // Shown for any loaded forecast while the direction is off. Was gated on the retired 5-day AI
  // model's run status (chronos_companion, "success" on every published forecast), not on anything
  // about the direction itself (GG 2026-12-18).
  const directionOffParagraph = fc && !dirState.on
    ? `<p class="meth-text">${t(offKey)}</p>`
    : "";

  // XSS-safe: driftSentence/directionOffParagraph are t() catalogue literals only.
  body.innerHTML = `
    <p class="meth-text">${t("accSummaryIntro")}${driftSentence}</p>
    ${directionOffParagraph}
    <p class="meth-text"><a class="how-we-know-link" href="how-we-know.html">${t("accSummaryLinkText")}</a></p>
  `;
}

// PAGE V2 (item 6, flagged OFF -- STOP gate for GG) ------------------------------------
// A proposed page built around the product's five jobs, each answered ONCE: price now,
// how sure, how much it could move, is it a good price, what will I pay. Everything below
// is gated behind isFeatureOn("page_v2"); each optional card (F1-F4) is ADDITIONALLY gated
// behind its own flag. With every flag off (the merge default) renderFlaggedFeatures() below
// adds NOTHING to the DOM -- same "flags off -> zero-diff DOM" guarantee the old inert
// scaffold this replaces had, still proven by tests/test_feature_flags_headless.js.
//
// Pure data/build functions (no DOM) are kept separate from the one DOM-mounting function
// (renderFlaggedFeatures itself) so tests/test_page_v2.js can exercise them directly via
// tests/helpers/load_app.js -- see that file for why a DOM-touching function can't be
// meaningfully unit-tested the same way.

// -- JOB 1: PRICE NOW -- reuses the exact tier logic renderHero() already applies (see its
// own isEstimateTier comment) -- never a second, possibly-diverging read of price_source.
function computePriceNowJob(readings, forecast) {
  if (!readings || readings.length === 0) return null;
  const latest = readings[readings.length - 1];
  const isEstimateTier = forecast && (
    forecast.price_source === "ibja_calibrated" || forecast.price_source === "fusion_consensus"
  ) && forecast.current_22k != null;
  const price = isEstimateTier ? forecast.current_22k : latest["22k"];
  const sourceKey = forecast?.price_source === "fusion_consensus" ? "pv2SourceConsensus"
    : forecast?.price_source === "ibja_calibrated" ? "pv2SourceEstimate"
    : "pv2SourceConfirmed";
  return { price, sourceLabel: t(sourceKey) };
}

// -- JOB 2: HOW SURE -- the band's measured coverage stated once, in plain words. Reuses
// deriveMeasuredBandCoverage (same fail-closed 14-day staleness rule as the stale-banner's
// own confidence clause) so this page never disagrees with that one about the same number.
function computeConfidenceNote(bandCoverage) {
  const measured = deriveMeasuredBandCoverage(bandCoverage);
  return measured ? t("pv2ConfidenceNote", { frac: fractionOutOf10Phrase(measured.coverage) }) : null;
}

// -- JOB 3: HOW MUCH COULD IT MOVE (1-day + 7-day) --------------------------------------
// weekly_range_shadow_log.json (scripts/run_weekly_range_shadow.py, ml/weekly_range.py) issues
// BOTH a "1d" and a "week" range per publication day, forward-only from 2026-09-24 -- so on
// this file alone, entries only start appearing after that date and there is nothing to read
// for a while yet. next_day_range_shadow.json has no producing pipeline on master as of this
// PR; its shape is unknown, so it is read defensively (lo/hi numbers only, several plausible
// key names) and simply ignored if absent or malformed -- same "render nothing" contract as
// every other not-yet-shipped data file this page reads. RANGE_SHADOW_MAX_AGE_DAYS is
// BAND_COVERAGE_MAX_AGE_DAYS itself, not a separately-maintained duplicate literal (GG's G4
// freshness audit, 2026-09-25 -- one constant governs every accuracy/coverage/freshness claim
// page_v2 shows) -- fails closed (no range shown) rather than asserting a stale one. There is
// deliberately NO live fallback for the 7-day statement: forecast.json's own headline window
// is 5 trading days, not 7, and item 3 of the brief explicitly forbids reusing the 5-day
// volatility note here (no competing bands) -- so until weekly_range_shadow_log.json has a
// matured "week" entry, that statement is simply omitted rather than mismatch the horizon it
// claims.
const RANGE_SHADOW_MAX_AGE_DAYS = BAND_COVERAGE_MAX_AGE_DAYS;

function pickRangeShadowEntry(shadowLog, horizon, nowMs = Date.now()) {
  const entries = Array.isArray(shadowLog?.entries) ? shadowLog.entries : [];
  const matching = entries.filter(e =>
    e && e.horizon === horizon && typeof e.lo === "number" && typeof e.hi === "number" && typeof e.as_of === "string"
  );
  if (matching.length === 0) return null;
  matching.sort((a, b) => (a.as_of < b.as_of ? 1 : -1)); // descending YYYY-MM-DD, lexical sort is safe here
  const latest = matching[0];
  const ageDays = (nowMs - Date.parse(latest.as_of)) / 86_400_000;
  // rule 98a: fail closed on a FUTURE as_of too (ageDays < 0), same reasoning as
  // deriveMeasuredBandCoverage above -- ageDays <= MAX alone let a future date pass as fresh.
  if (!(ageDays >= 0 && ageDays <= RANGE_SHADOW_MAX_AGE_DAYS)) return null;
  return { low: latest.lo, high: latest.hi };
}

function computeMoveRangeJob(fc, nextDayRangeShadow, weeklyRangeShadowLog, bandCoverage, nowMs = Date.now()) {
  // nowMs must reach the freshness check too: tests (and any caller) pass a fixed clock, and a
  // silent fallback to Date.now() made test_page_v2 fail on 2026-10-06 once a fixture aged past
  // 14 days of the real clock, which turned every bot PR's pwa-js check red.
  const measured = deriveMeasuredBandCoverage(bandCoverage, nowMs);
  const oddsClause = measured ? t("pv2RangeOddsClause", { frac: fractionOutOf10Phrase(measured.coverage) }) : "";

  let oneDay = (nextDayRangeShadow && typeof nextDayRangeShadow.lo === "number" && typeof nextDayRangeShadow.hi === "number")
    ? { low: nextDayRangeShadow.lo, high: nextDayRangeShadow.hi }
    : pickRangeShadowEntry(weeklyRangeShadowLog, "1d", nowMs);
  if (!oneDay) {
    // Brief's own explicit final fallback: the current live next-trading-day conformal band,
    // same source as renderModelSignal()'s tomorrowRangeHtml (hl.lower/upper).
    const hl = fc?.headline;
    const lower = hl?.lower ?? fc?.lower;
    const upper = hl?.upper ?? fc?.upper;
    if (typeof lower === "number" && typeof upper === "number") oneDay = { low: lower, high: upper };
  }
  const sevenDay = pickRangeShadowEntry(weeklyRangeShadowLog, "week", nowMs);

  return {
    oneDayNote: oneDay
      ? t("pv2RangeOneDay", { low: fmtINR(Math.round(oneDay.low)), high: fmtINR(Math.round(oneDay.high)) }) + oddsClause
      : null,
    sevenDayNote: sevenDay
      ? t("pv2RangeSevenDay", { low: fmtINR(Math.round(sevenDay.low)), high: fmtINR(Math.round(sevenDay.high)) }) + oddsClause
      : null,
  };
}

// -- JOB 4a: WEEKLY PRICE COMPARISON (F3, good_price_v2) --------------------------------
// One reading per distinct week (the LATEST reading recorded that week), comparing today's
// price against each of the past `windowWeeks` weeks -- the brief's own worked example
// ("lower than on 7 of the last 10 weeks"). Purely descriptive: never implies a future move,
// mirrors computeGoodPriceSignals' data-sufficiency degrade (a plain "not enough weeks yet"
// note instead of guessing). Today's own week is excluded -- comparing today to itself is
// vacuous. weekKeyIST groups by Monday-start week in IST; the key itself is never shown,
// only used to dedupe.
function weekKeyIST(date) {
  // Timezone-independent: read the IST calendar date as parts, then do the Monday
  // arithmetic in UTC. (The earlier version re-parsed a locale string as the viewer's
  // local time and read it back with toISOString(), so around midnight one IST week
  // could land under two keys -- "13 weeks" then covered only ~6.5 real weeks.)
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(date);
  const get = (type) => Number(parts.find((x) => x.type === type).value);
  const utc = new Date(Date.UTC(get("year"), get("month") - 1, get("day")));
  const dayIdx = (utc.getUTCDay() + 6) % 7; // Monday=0 ... Sunday=6
  utc.setUTCDate(utc.getUTCDate() - dayIdx);
  return utc.toISOString().slice(0, 10);
}

const MIN_WEEKS_COMPARISON = 3; // below this, an "N of M weeks" claim is too thin to be honest

function computeWeeklyPriceComparison(readings, windowWeeks) {
  if (!readings || readings.length < 2) return null;
  const latestReading = readings[readings.length - 1];
  const current = latestReading["22k"];
  const currentWeek = weekKeyIST(new Date(latestReading.timestamp));

  const byWeek = new Map();
  for (const r of readings) {
    const wk = weekKeyIST(new Date(r.timestamp));
    if (wk === currentWeek) continue;
    const prior = byWeek.get(wk);
    if (!prior || new Date(r.timestamp) > new Date(prior.timestamp)) byWeek.set(wk, r);
  }
  const weeks = [...byWeek.values()]
    .sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp))
    .slice(0, windowWeeks);
  const n = weeks.length;
  if (n < MIN_WEEKS_COMPARISON) {
    return { n, lower: null, higher: null, note: t("pv2WeeklyTooLittleData") };
  }

  const lower  = weeks.filter(r => current < r["22k"]).length; // today cheaper than that week's reading
  const higher = weeks.filter(r => current > r["22k"]).length;
  const note = lower === higher
    ? t("pv2WeeklyAboutSame", { n })
    : lower > higher
      ? t("pv2WeeklyLower", { count: lower, n })
      : t("pv2WeeklyHigher", { count: higher, n });
  return { n, lower, higher, note };
}

// Plain descriptor, not a DOM node -- kept side-effect-free so it's directly unit-testable;
// pv2MountCard() (below) is the only place that turns one of these into real DOM.
function pv2BuildGoodPriceCard(readings) {
  const histRows = historyRows(readings).rows; // multi-day history: the chart's series (GG 3d)
  const cmp30 = computeWeeklyPriceComparison(histRows, 4);  // ~last month, weekly cadence
  const cmp90 = computeWeeklyPriceComparison(histRows, 13); // ~last three months, weekly cadence
  if (!cmp30 && !cmp90) return null;
  const paragraphs = [];
  if (cmp30) paragraphs.push(`${t("pv2Weekly30dLabel")} ${cmp30.note}`);
  if (cmp90) paragraphs.push(`${t("pv2Weekly90dLabel")} ${cmp90.note}`);
  return { className: "pv2-good-price", dataFeature: "good_price_v2", heading: t("pv2Job4Heading"), paragraphs };
}

// -- F1: STORE MARKUP METER (markup_meter) -----------------------------------------------
// data/markup_today.json has no producing pipeline on master as of this PR (see
// feat/markup-meter-model, unmerged) -- schema below is a defensive best guess, accepting a
// few plausible field-name shapes, and returns null (render nothing) if none of them resolve
// to an honest "higher/lower/usual" classification. Update this reader once that branch's
// real schema lands. Tanishq vs the market only (no store-to-store comparison -- terms
// decision pending GG, see PR body).
const MARKUP_LOW_TERTILE = 33, MARKUP_HIGH_TERTILE = 67; // placeholder percentile split, see comment above

function readMarkupToday(markupToday) {
  if (!markupToday || typeof markupToday.markup_pct !== "number") return null;
  const pct = markupToday.markup_pct;
  if (markupToday.category === "higher" || markupToday.category === "lower" || markupToday.category === "usual") {
    return { pct, categoryKey: markupToday.category };
  }
  if (typeof markupToday.usual_low_pct === "number" && typeof markupToday.usual_high_pct === "number") {
    const categoryKey = pct < markupToday.usual_low_pct ? "lower" : pct > markupToday.usual_high_pct ? "higher" : "usual";
    return { pct, categoryKey };
  }
  if (typeof markupToday.percentile === "number") {
    const categoryKey = markupToday.percentile <= MARKUP_LOW_TERTILE ? "lower"
      : markupToday.percentile >= MARKUP_HIGH_TERTILE ? "higher" : "usual";
    return { pct, categoryKey };
  }
  return null; // can't honestly classify -- render nothing rather than guess
}

function pv2BuildMarkupCard(markupToday) {
  const m = readMarkupToday(markupToday);
  if (!m) return null;
  const suffixKey = m.categoryKey === "higher" ? "pv2MarkupSuffixHigher"
    : m.categoryKey === "lower" ? "pv2MarkupSuffixLower" : "pv2MarkupSuffixUsual";
  const line = t("pv2MarkupLine", { pct: Math.round(m.pct), suffix: t(suffixKey) });
  return { className: "pv2-markup", dataFeature: "markup_meter", heading: t("pv2MarkupHeading"), paragraphs: [line] };
}

// -- F2/F4: WAIT-OR-BUY (wait_or_buy) + EVENT WATCH (event_watch) -----------------------
// Both render their sentence(s) verbatim, exactly as their own pipeline produced them --
// never rebuilt or re-worded here (the brief is explicit: never add an expected-saving
// figure on top of wait_or_buy's own sentence, for instance). F2's real producer (PR #2020 /
// ADR 049, now on master) ships data/wait_or_buy_today.json with sentences nested under
// `horizons.<N>.sentence` (N = "1"/"2"/"7"), never a top-level `sentence`/`sentences` --
// that top-level shape was this reader's original guess before the real pipeline shipped
// and is kept below for back-compat (F4/event_watch has no producing pipeline yet and its
// eventual shape is unknown, so it may still use it). Horizon keys are read numerically
// ascending (1-day statement before 7-day) and any horizon missing/malformed `sentence` is
// skipped rather than failing the whole card -- but a payload with zero usable sentences
// anywhere still returns null (render nothing, never a blank card).
function pv2ExtractSentences(payload) {
  if (!payload) return null;
  if (Array.isArray(payload.sentences) && payload.sentences.length > 0 && payload.sentences.every(s => typeof s === "string")) {
    return payload.sentences;
  }
  if (typeof payload.sentence === "string" && payload.sentence.length > 0) return [payload.sentence];
  if (payload.horizons && typeof payload.horizons === "object" && !Array.isArray(payload.horizons)) {
    const horizonKeys = Object.keys(payload.horizons)
      .filter(k => Number.isFinite(Number(k)))
      .sort((a, b) => Number(a) - Number(b));
    const sentences = horizonKeys
      .map(k => payload.horizons[k]?.sentence)
      .filter(s => typeof s === "string" && s.length > 0);
    if (sentences.length > 0) return sentences;
  }
  return null;
}

function pv2BuildWaitOrBuyCard(waitOrBuy) {
  const sentences = pv2ExtractSentences(waitOrBuy);
  if (!sentences) return null;
  return { className: "pv2-wait-or-buy", dataFeature: "wait_or_buy", heading: t("pv2WaitOrBuyHeading"), paragraphs: sentences };
}

function pv2BuildEventWatchCard(eventWatch) {
  const sentences = pv2ExtractSentences(eventWatch);
  if (!sentences) return null;
  return { className: "pv2-event-watch", dataFeature: "event_watch", heading: t("pv2EventWatchHeading"), paragraphs: sentences };
}

// Turns a card descriptor (see the pv2Build*Card functions above) into a real DOM node via
// textContent assignment only, never innerHTML -- F2/F4's sentence content originates
// outside the i18n catalogue (produced by a separate pipeline, see their builders' own
// comment), so this path never HTML-parses anything that came from a data file.
function pv2MountCard(descriptor) {
  if (!descriptor) return null;
  const card = document.createElement("div");
  card.className = `pv2-card ${descriptor.className}`;
  card.dataset.feature = descriptor.dataFeature;
  const h = document.createElement("h3");
  h.textContent = descriptor.heading;
  card.appendChild(h);
  for (const para of descriptor.paragraphs) {
    const el = document.createElement("p");
    el.textContent = para;
    card.appendChild(el);
  }
  return card;
}

// Pure -- returns an HTML string, no DOM -- so tests/test_page_v2.js can assert on its
// content directly. XSS-safe: rupee()/fmtINR wrap numbers only; every other interpolated
// value is a t() catalogue string (pv2Source*/pv2Confidence*/pv2Range*) -- no external data
// reaches this innerHTML (F1-F4's data-sourced content is mounted separately via
// pv2MountCard()'s textContent path, never through this function).
function pv2BuildCoreHtml(fc, readings, bandCoverage, nextDayRangeShadow, weeklyRangeShadowLog) {
  const priceJob = computePriceNowJob(readings, fc);
  const confidenceNote = computeConfidenceNote(bandCoverage);
  const moveJob = computeMoveRangeJob(fc, nextDayRangeShadow, weeklyRangeShadowLog, bandCoverage);

  const priceHtml = priceJob
    ? `<p class="pv2-price-value">${rupee(priceJob.price)}</p><p class="pv2-price-source">${priceJob.sourceLabel}</p>`
    : `<p>${t("pv2PriceUnavailable")}</p>`;

  const confidenceHtml = `<p>${confidenceNote ?? t("pv2ConfidenceUnknown")}</p>`;

  const moveParas = [moveJob.oneDayNote, moveJob.sevenDayNote].filter(Boolean);
  const moveHtml = moveParas.length
    ? moveParas.map(para => `<p>${para}</p>`).join("")
    : `<p>${t("pv2RangeUnavailable")}</p>`;

  return `
    <div class="pv2-card pv2-price-now" data-feature="page_v2" data-pv2-job="price_now">
      <h3>${t("pv2Job1Heading")}</h3>
      ${priceHtml}
    </div>
    <div class="pv2-card pv2-confidence" data-feature="page_v2" data-pv2-job="how_sure">
      <h3>${t("pv2Job2Heading")}</h3>
      ${confidenceHtml}
    </div>
    <div class="pv2-card pv2-move-range" data-feature="page_v2" data-pv2-job="how_much_move">
      <h3>${t("pv2Job3Heading")}</h3>
      ${moveHtml}
    </div>
    <div class="pv2-slot" id="pv2-good-price-slot" data-feature="page_v2" data-pv2-job="good_price"></div>
    <div class="pv2-card pv2-what-you-pay" data-feature="page_v2" data-pv2-job="what_you_pay">
      <h3>${t("pv2Job5Heading")}</h3>
      <div class="pv2-slot" id="pv2-calculator-slot"></div>
    </div>
    <div class="pv2-slot" id="pv2-extras-slot" data-feature="page_v2"></div>
  `;
}

// Real per-flag renderers, replacing the old inert demo scaffold now that a first real
// feature ships behind every flag in FEATURE_FLAGS. page_v2 gates the whole five-jobs
// surface; each optional card (F1-F4) is ADDITIONALLY gated by its own flag, checked here
// (not inside the pv2Build*Card functions themselves, which stay flag-agnostic and pure so
// they can be unit-tested without loading flags.js -- see tests/helpers/load_app.js, which
// does not load flags.js). A sub-flag can in principle be true while page_v2 is not (GG only
// ever ships them together in practice, see PR body) -- in that edge case the card mounts
// directly on <body> instead of inside the (nonexistent) page_v2 container, so the flag's
// effect stays independently provable end to end -- tests/test_feature_flags_headless.js's
// own generic "a flag hardcoded true DOES render a [data-feature] element" check relies on
// exactly this (see that test's own comment for which flag it now hardcodes and why).
//
// Called exactly once, from init() -- NOT re-called from applyLanguage() on a language
// toggle: every page_v2 string is English-only by design (see i18n.js's own comment on the
// pv2* keys) and fmtINR/rupee are locale-invariant ("en-IN" always, see their own
// definitions), so a language toggle has nothing to change here yet. Revisit once Hindi
// copy is added for these keys. Also NOT re-called from refreshData() -- page_v2 does not
// yet refresh live; flagged OFF today, so this has no visible effect either way (left as a
// documented follow-up, see PR body).
function renderFlaggedFeatures(fc, readings, bandCoverage, extras = {}) {
  const {
    markupToday = null, waitOrBuy = null, eventWatch = null,
    nextDayRangeShadow = null, weeklyRangeShadowLog = null,
  } = extras;

  const goodPriceEl = isFeatureOn("good_price_v2") ? pv2MountCard(pv2BuildGoodPriceCard(readings)) : null;
  const markupEl    = isFeatureOn("markup_meter") ? pv2MountCard(pv2BuildMarkupCard(markupToday)) : null;
  const waitEl      = isFeatureOn("wait_or_buy")   ? pv2MountCard(pv2BuildWaitOrBuyCard(waitOrBuy)) : null;
  const eventEl     = isFeatureOn("event_watch")   ? pv2MountCard(pv2BuildEventWatchCard(eventWatch)) : null;

  if (!isFeatureOn("page_v2")) {
    [goodPriceEl, markupEl, waitEl, eventEl].forEach(el => { if (el) document.body.appendChild(el); });
    return;
  }

  const container = document.createElement("section");
  container.id = "page-v2";
  container.className = "pv2-container";
  container.dataset.feature = "page_v2";
  container.setAttribute("aria-label", t("pv2AriaLabel"));
  container.innerHTML = pv2BuildCoreHtml(fc, readings, bandCoverage, nextDayRangeShadow, weeklyRangeShadowLog);

  // Single container toggle (brief's own requirement): .layout-grid already wraps every
  // pre-existing section (hero + everything else) as ONE div -- no HTML change needed to
  // hide them all, which is what keeps the flags-off DOM byte-for-byte identical to
  // master's (nothing here runs at all when page_v2 is off).
  const oldSections = document.querySelector(".layout-grid");
  if (oldSections) oldSections.hidden = true;
  // Mounted directly after the hidden .layout-grid -- i.e. where the old sections were,
  // above the site footer -- not appended after the footer at the end of <main>.
  if (oldSections) oldSections.after(container);
  else (document.querySelector("main") ?? document.body).appendChild(container);

  // Job 5: relocate the existing, unchanged calculator -- bindCalculatorInputs() already
  // bound its listeners in init() to this exact node, and renderCalculator()'s own reads/
  // writes are all by child id (calc-grams, calc-results, ...), never relative to this
  // section's position in the tree -- so moving the live node (not cloning it) keeps every
  // bit of its behaviour intact.
  const calcSection = document.getElementById("calculator-section");
  const calcSlot = container.querySelector("#pv2-calculator-slot");
  if (calcSection && calcSlot) calcSlot.appendChild(calcSection);

  const goodPriceSlot = container.querySelector("#pv2-good-price-slot");
  if (goodPriceSlot && goodPriceEl) goodPriceSlot.appendChild(goodPriceEl);
  if (goodPriceSlot && markupEl) goodPriceSlot.appendChild(markupEl);

  const extrasSlot = container.querySelector("#pv2-extras-slot");
  if (extrasSlot && waitEl) extrasSlot.appendChild(waitEl);
  if (extrasSlot && eventEl) extrasSlot.appendChild(eventEl);
}

// ─── NARROWING-RANGE CARD (flag narrowing_range, OFF) ───────────────────────────────────────
// "Where the next official rate may land": the estimated range for the next official rate at each
// update time of the day, drawn on ONE rupee axis so a range that narrows (or whose centre moves)
// is visible. Design, the six design-review conditions and how each is met:
// docs/design/NARROWING_RANGE_CARD.md ("Build" section). The flag is turned on only when an ADR 082
// band passes its promotion rule (GG pre-approved turning it on then); nothing produces the data
// today, so even with the flag on the card renders NOTHING until forecast.json carries the block.
//
// DATA CONTRACT -- forecast.json -> "narrowing" (every field is validated; any invalid value, an
// absent block, or issued_at older than 3 h renders nothing):
//   {
//     "issued_at":      ISO 8601 UTC, e.g. "2026-12-20T06:30:00Z"  (the current slot's issue time)
//     "target_kind":    "am" | "pm"             (which official rate the ranges are for)
//     "target_fix_at":  ISO 8601 UTC            (when that official rate is published)
//     "band":           "E3c" | "R4c"           (the promoted ADR 082 band; not shown to visitors)
//     "unit":           "rs_per_g_22k"          (rupees per gram, 22K; anything else is refused)
//     "slots": [ { "issue_at": ISO UTC, "hours_to_fix": number, "lo": number, "hi": number,
//                  "centre": number } ... ]     (ordered by issue_at; the LAST is the current one,
//                                                 and its issue_at equals issued_at; [] = nothing
//                                                 issued yet today -> the "empty" state.
//                                                 "centre" is ABSENT until P4 passes its own rule
//                                                 (GG, 2026-12-26): the card then draws no tick)
//     "next_issue_at":  ISO UTC | null          (optional; only the empty state reads it)
//     "live_record":    { "n": int, "k": int } | null   (live days scored / landed inside; the
//                                                 coverage line shows only when n >= 10)
//   }
// States: loading (forecast.json in flight), error (fetch failed; has a Retry that re-fetches),
// empty (valid block, no slot yet), data. Block absent / invalid / stale => no DOM at all.
const NARROWING_MAX_AGE_MS = 3 * 60 * 60 * 1000;      // design: hide, never guess, when older than 3 h
const NARROWING_FUTURE_SKEW_MS = 5 * 60 * 1000;       // tolerated clock skew for an issued_at "in the future"
const NARROWING_MAX_HORIZON_H = 48;                   // no slot can be more than two days before its fix
const NARROWING_HOURS_TOLERANCE_H = 0.25;             // hours_to_fix must match (fix - issue) within this
const NARROWING_MIN_LIVE_DAYS = 10;                   // coverage line needs at least this many live days
const NARROWING_BANDS = ["E3c", "R4c"];
const NARROWING_UNIT = "rs_per_g_22k";
const NARROWING_ISO_UTC = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/;

let narrowingFc = undefined;   // undefined: forecast in flight (loading); null: fetch failed (error); else the forecast
let narrowingTimer = null;     // re-renders the card when its data turns 3 h old, so a long-open tab hides it

function narrowingOn() {
  // Never throws: flags.js is a separate script and may be absent (bare test sandbox) -> off.
  return typeof isFeatureOn === "function" && isFeatureOn("narrowing_range");
}

function narrowingParseIso(s) {
  if (typeof s !== "string" || !NARROWING_ISO_UTC.test(s)) return null;
  const ms = Date.parse(s);
  return Number.isFinite(ms) ? ms : null;
}

function narrowingIsNum(x) {
  return typeof x === "number" && Number.isFinite(x);
}

// Validates the whole block. Returns a normalised object (times as epoch ms) or null.
function narrowingValidate(block, nowMs = Date.now()) {
  if (!block || typeof block !== "object" || Array.isArray(block)) return null;
  const issuedMs = narrowingParseIso(block.issued_at);
  if (issuedMs === null) return null;
  const age = nowMs - issuedMs;
  if (age > NARROWING_MAX_AGE_MS || age < -NARROWING_FUTURE_SKEW_MS) return null;
  if (block.target_kind !== "am" && block.target_kind !== "pm") return null;
  const fixMs = narrowingParseIso(block.target_fix_at);
  if (fixMs === null || fixMs <= issuedMs || fixMs - issuedMs > NARROWING_MAX_HORIZON_H * 3600000) return null;
  if (!NARROWING_BANDS.includes(block.band)) return null;
  if (block.unit !== NARROWING_UNIT) return null;
  let nextIssueMs = null;
  if (block.next_issue_at !== undefined && block.next_issue_at !== null) {
    nextIssueMs = narrowingParseIso(block.next_issue_at);
    if (nextIssueMs === null || nextIssueMs <= issuedMs) return null;
  }
  // live_record must be present: explicit null, or two sane integers.
  let liveRecord = null;
  const lr = block.live_record;
  if (lr === undefined) return null;
  if (lr !== null) {
    if (typeof lr !== "object" || Array.isArray(lr)) return null;
    if (!Number.isInteger(lr.n) || !Number.isInteger(lr.k)) return null;
    if (lr.n < 0 || lr.k < 0 || lr.k > lr.n || lr.n > 100000) return null;
    liveRecord = { n: lr.n, k: lr.k };
  }
  if (!Array.isArray(block.slots) || block.slots.length > 12) return null;
  const slots = [];
  let prevMs = -Infinity;
  for (const s of block.slots) {
    if (!s || typeof s !== "object" || Array.isArray(s)) return null;
    const issueMs = narrowingParseIso(s.issue_at);
    if (issueMs === null || issueMs <= prevMs || issueMs > fixMs) return null;
    if (!narrowingIsNum(s.hours_to_fix) || s.hours_to_fix < 0 || s.hours_to_fix > NARROWING_MAX_HORIZON_H) return null;
    if (Math.abs(s.hours_to_fix - (fixMs - issueMs) / 3600000) > NARROWING_HOURS_TOLERANCE_H) return null;
    if (!narrowingIsNum(s.lo) || !narrowingIsNum(s.hi)) return null;
    if (!(s.lo > 0 && s.hi > s.lo && s.hi < 1e6)) return null;
    if (s.centre !== undefined && !(narrowingIsNum(s.centre) && s.centre >= s.lo && s.centre <= s.hi)) return null;
    slots.push({ issueMs, hoursToFix: s.hours_to_fix, lo: s.lo, hi: s.hi, centre: s.centre });
    prevMs = issueMs;
  }
  if (slots.length > 0 && slots[slots.length - 1].issueMs !== issuedMs) return null;
  return { issuedMs, fixMs, targetKind: block.target_kind, band: block.band, nextIssueMs, liveRecord, slots };
}

// One absolute rupee axis over the union of every slot's range (condition 1). Each row's bar sits at
// its true position on that axis, so a moving centre is visible; the last row is the current one.
function narrowingLayout(slots) {
  const axisLo = Math.min(...slots.map((s) => s.lo));
  const axisHi = Math.max(...slots.map((s) => s.hi));
  const span = axisHi - axisLo;
  const pct = (v) => Math.round(((v - axisLo) / span) * 10000) / 100;
  const rows = slots.map((s, i) => ({
    ...s,
    leftPct: pct(s.lo),
    widthPct: Math.round(((s.hi - s.lo) / span) * 10000) / 100,
    centrePct: s.centre === undefined ? null : pct(s.centre),
    current: i === slots.length - 1,
  }));
  return { axisLo, axisHi, rows };
}

// Local time of an instant in the visitor's own zone, with the zone named and the weekday added only
// when that local day differs from the visitor's today (condition 2: no hard-coded UTC clock times).
// `timeZone` is for tests only; the page passes nothing (visitor's zone).
function narrowingTimeLabel(ms, nowMs = Date.now(), timeZone) {
  const locale = currentLang === "hi" ? "hi-IN" : "en-IN";
  const base = { timeZone };
  const parts = new Intl.DateTimeFormat(locale, {
    ...base, hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short",
  }).formatToParts(new Date(ms));
  const part = (type) => parts.find((p) => p.type === type)?.value ?? "";
  const dayKey = (v) => new Intl.DateTimeFormat("en-CA", { ...base, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(v));
  const weekday = dayKey(ms) !== dayKey(nowMs)
    ? new Intl.DateTimeFormat(locale, { ...base, weekday: "short" }).format(new Date(ms)) + " "
    : "";
  return `${weekday}${part("hour")}:${part("minute")} ${part("timeZoneName")}`;
}

function narrowingFmtHours(h) {
  const r = Math.round(h * 10) / 10;
  return Number.isInteger(r) ? String(r) : r.toFixed(1);
}

function narrowingEsc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// fc: undefined = loading, null = fetch failed, object = forecast.json. Returns the state to draw, or
// null for "draw nothing" (block absent / invalid / stale).
function narrowingResolve(fc, nowMs = Date.now()) {
  if (fc === undefined) return { kind: "loading" };
  if (fc === null) return { kind: "error" };
  const data = narrowingValidate(fc.narrowing, nowMs);
  if (!data) return null;
  if (data.slots.length === 0) return { kind: "empty", data };
  return { kind: "data", data };
}

// Pure: the card's inner HTML in three parts (head, live range line, body) so a slot change can update
// the live region IN PLACE (a re-created live region is not announced). live is null outside "data".
function narrowingBuildParts(state, nowMs = Date.now(), timeZone) {
  const title = `<h2 class="nr-title" id="nr-title">${narrowingEsc(t("nrTitle"))}</h2>`;
  if (state.kind === "loading") {
    // Skeleton is aria-hidden and carries no label: the visible sentence is the only text, read once.
    return {
      head: title,
      live: null,
      body: `<div class="nr-skeleton" aria-hidden="true"><div class="skel nr-skel-line"></div><div class="skel nr-skel-bar"></div></div>` +
        `<p class="nr-state">${narrowingEsc(t("nrLoading"))}</p>`,
    };
  }
  if (state.kind === "error") {
    return {
      head: title,
      live: null,
      body: `<p class="nr-state" role="alert">${narrowingEsc(t("nrError"))}</p>` +
        `<button type="button" class="nr-retry" data-nr-retry>${narrowingEsc(t("nrRetry"))}</button>`,
    };
  }
  const d = state.data;
  if (state.kind === "empty") {
    const next = d.nextIssueMs !== null && d.nextIssueMs > nowMs
      ? t("nrEmptyNext", { at: narrowingTimeLabel(d.nextIssueMs, nowMs, timeZone) })
      : t("nrEmptyNeutral");
    return { head: title, live: null, body: `<p class="nr-state">${narrowingEsc(t("nrEmpty"))} ${narrowingEsc(next)}</p>` };
  }
  const { axisLo, axisHi, rows } = narrowingLayout(d.slots);
  const cur = rows[rows.length - 1];
  const fixLabel = narrowingTimeLabel(d.fixMs, nowMs, timeZone);
  const rowHtml = rows.map((r) => {
    const label = narrowingTimeLabel(r.issueMs, nowMs, timeZone);
    const tickCls = r.current ? "nr-tick nr-tick--current" : "nr-tick";
    const barCls = r.current ? "nr-bar nr-bar--current" : "nr-bar";
    return `<li class="nr-row${r.current ? " nr-row--current" : ""}"${r.current ? ' aria-current="true"' : ""}>` +
      `<div class="nr-row-head"><span class="nr-row-time">${narrowingEsc(label)}${r.current ? ` <span class="nr-badge">${narrowingEsc(t("nrLatest"))}</span>` : ""}</span>` +
      `<span class="nr-row-hours">${narrowingEsc(t("nrRowHours", { h: narrowingFmtHours(r.hoursToFix) }))}</span></div>` +
      `<div class="nr-track" aria-hidden="true"><span class="${barCls}" style="left:${r.leftPct}%;width:${r.widthPct}%"></span>` +
      `${r.centrePct === null ? "" : `<span class="${tickCls}" style="left:${r.centrePct}%"></span>`}</div>` +
      `<div class="nr-row-range">${rupee(r.lo)} – ${rupee(r.hi)}</div></li>`;
  }).join("");
  const lr = d.liveRecord;
  const liveLine = lr && lr.n >= NARROWING_MIN_LIVE_DAYS
    ? `<p class="nr-live-record">${narrowingEsc(t("nrLiveRecord", { n: lr.n, k: lr.k }))}</p>` : "";
  return {
    head: title + `<p class="nr-updated">${narrowingEsc(t("nrUpdated", { at: narrowingTimeLabel(cur.issueMs, nowMs, timeZone) }))}</p>`,
    live: `<p class="nr-lead">${narrowingEsc(t("nrLead", { fix: fixLabel }))}</p><p class="nr-range">${rupee(cur.lo)} – ${rupee(cur.hi)}</p>`,
    body: `<ul class="nr-rows" aria-label="${narrowingEsc(t("nrRowsAria"))}">${rowHtml}</ul>` +
      `<div class="nr-axis" aria-hidden="true"><span>${rupee(axisLo)}</span><span>${rupee(axisHi)}</span></div>` +
      `<p class="nr-note">${narrowingEsc(t("nrNote"))}</p>${liveLine}`,
  };
}

function narrowingAssemble(parts) {
  return `<div data-nr-part="head">${parts.head}</div>` +
    (parts.live !== null ? `<div class="nr-range-line" aria-live="polite" aria-atomic="true">${parts.live}</div>` : "") +
    `<div data-nr-part="body">${parts.body}</div>`;
}

function narrowingCardElement() {
  let card = document.getElementById("narrowing-card");
  if (card) return card;
  card = document.createElement("section");
  card.id = "narrowing-card";
  card.className = "nr-card";
  card.dataset.feature = "narrowing_range";
  card.setAttribute("aria-labelledby", "nr-title");
  card.setAttribute("tabindex", "-1"); // so Retry can hand focus to the card instead of dropping it
  card.addEventListener("click", (e) => {
    if (e.target.closest && e.target.closest("[data-nr-retry]")) narrowingRetry();
  });
  // Under the hero: first child of the right-hand column (mobile: directly after the hero card).
  const host = document.querySelector(".layout-right") ?? document.querySelector("main") ?? document.body;
  host.insertBefore(card, host.firstChild);
  return card;
}

// Draws (or removes) the card from narrowingFc. A no-op, touching nothing, while the flag is off.
function renderNarrowingCard() {
  if (!narrowingOn()) return;
  if (narrowingTimer !== null) { clearTimeout(narrowingTimer); narrowingTimer = null; }
  const nowMs = Date.now();
  const state = narrowingResolve(narrowingFc, nowMs);
  const existing = document.getElementById("narrowing-card");
  if (!state) { if (existing) existing.remove(); return; }
  const card = narrowingCardElement();
  const parts = narrowingBuildParts(state, nowMs);
  card.setAttribute("aria-busy", state.kind === "loading" ? "true" : "false");
  if (state.kind === "data" && card.dataset.nrState === "data" && card.querySelector(".nr-range-line")) {
    // Same kind again (new slot, language switch): update each part in place so the live region
    // survives and the new range is announced once.
    card.querySelector("[data-nr-part=head]").innerHTML = parts.head;
    card.querySelector(".nr-range-line").innerHTML = parts.live;
    card.querySelector("[data-nr-part=body]").innerHTML = parts.body;
  } else {
    card.innerHTML = narrowingAssemble(parts);
  }
  card.dataset.nrState = state.kind;
  if (state.kind === "data" || state.kind === "empty") {
    const left = state.data.issuedMs + NARROWING_MAX_AGE_MS - nowMs + 1000;
    narrowingTimer = setTimeout(renderNarrowingCard, Math.min(Math.max(left, 1000), 2147483647));
  }
}

// Retry button: re-fetch forecast.json (loading state meanwhile), then redraw.
async function narrowingRetry() {
  narrowingFc = undefined;
  renderNarrowingCard();
  const card = document.getElementById("narrowing-card");
  if (card && card.focus) card.focus({ preventScroll: true });
  try {
    narrowingFc = await loadJSON(FORECAST_URL);
  } catch {
    narrowingFc = null;
  }
  renderNarrowingCard();
}

// D3: Lightweight data re-fetch — prices + forecast only.
// Assigns to a local `fresh` first (FIX 2): allReadings is only committed
// after both fetches resolve, keeping state consistent on partial failure.
async function refreshData() {
  const btn = document.getElementById("refresh-btn");
  if (btn) { btn.classList.add("refresh-btn--spinning"); btn.disabled = true; }
  try {
    const freshPromise = load();
    const fcPromise    = loadJSON(FORECAST_URL).catch(() => null);
    const derivedPromise = loadJSON(DERIVED_PRICES_URL).catch(() => null);
    const fresh = await freshPromise;
    const fc    = await fcPromise;
    const derived = await derivedPromise;
    if (derived) derivedSeries = derived; // keep the last good series on a failed re-fetch
    // longHistory is static (history before 2026-06 is closed): loaded once at init, not on refresh.
    allReadings  = fresh;
    lastForecast = fc;
    narrowingFc  = fc; // flag narrowing_range (OFF): no-op while off
    renderFreshness(allReadings, fc);
    renderComparisons(allReadings);
    renderHistory(allReadings);
    renderChart(allReadings, currentRange);
    renderHero(allReadings, fc);
    renderStaleBanner(fc, lastBandCoverage);
    renderTodaysRead(allReadings);
    renderModelSignal(fc, allReadings, lastBacktest, lastCoverage, lastDrift);
    renderDriverContext(fc);
    renderCalculator(allReadings, fc);
    renderBillResults(); // no-op unless bill_checker is on
    renderOldGoldResults(); // no-op unless old_gold is on
    loadSilver();
    renderNarrowingCard();
    updateOfflineBanner();
    // Ψ3C.2: stagger visible data cards to confirm refresh visually
    staggerEnter([
      document.getElementById("comparison-section"),
      document.querySelector(".karat-strip"),
      document.getElementById("calculator-section"),
      document.getElementById("model-signal-section"),
      document.getElementById("driver-context-section"),
    ]);
  } catch (err) {
    console.error("Refresh failed:", err);
    // Φ16-1: visible refresh-failure state — persists until next successful refresh.
    // renderStaleBanner() on the next success will reset this (it always hides first now).
    const banner = document.getElementById("stale-banner");
    if (banner) {
      const rel = allReadings.length > 0
        ? fmtRelative(allReadings[allReadings.length - 1].timestamp)
        : t("unknownTime");
      banner.textContent = t("bannerRefreshFailed", { rel });
      banner.hidden = false;
    }
  } finally {
    if (btn) { btn.classList.remove("refresh-btn--spinning"); btn.disabled = false; }
  }
}

function bindRangeToggle() {
  const buttons = document.querySelectorAll(".range-toggle button");
  buttons.forEach(btn => {
    btn.addEventListener("click", () => {
      if (btn.classList.contains("active")) return; // already selected — no-op
      buttons.forEach(b => { b.classList.remove("active"); b.setAttribute("aria-selected", "false"); });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      currentRange = btn.dataset.range;
      // Ψ3C.2: chart fade — fade out 150ms, render new data, fade in 200ms
      const wrap = document.querySelector(".chart-wrap");
      if (wrap) {
        wrap.classList.add("chart-fade-out");
        setTimeout(() => {
          renderChart(allReadings, currentRange);
          wrap.classList.remove("chart-fade-out");
          wrap.classList.add("chart-fade-in");
          wrap.addEventListener("animationend", () => wrap.classList.remove("chart-fade-in"), { once: true });
        }, 150);
      } else {
        renderChart(allReadings, currentRange);
      }
    });
  });
}

// ─── BOTTOM NAV SCROLLSPY ─────────────────────────────────────────────────────
// Option B: scroll-anchor nav. IntersectionObserver tracks which section is in view.
// Click handler uses scrollIntoView({behavior:"smooth"}); CSS scroll-margin-top handles
// the fixed header offset so sections don't slide under it.

const NAV_SECTIONS = [
  "section-home",
  "section-trend",
  "section-history",
  "section-info",
];

let navLockedUntil = 0;
function setActiveNav(activeId) {
  document.querySelectorAll(".bottom-nav-item").forEach(item => {
    const isActive = item.dataset.section === activeId;
    item.classList.toggle("active", isActive);
    item.setAttribute("aria-current", isActive ? "page" : "false");
  });
}

function initBottomNav() {
  const navItems = document.querySelectorAll(".bottom-nav-item");

  // Click: prevent default anchor jump, use smooth scrollIntoView instead.
  // CSS scroll-margin-top on each section accounts for the 52px header.
  //
  // iOS race fix (WI-Φ9B-3): the old order was scrollIntoView() then el.open=true.
  // On iOS, el.open=true triggers a layout reflow that cancels the in-flight smooth
  // scroll, so tap 1 opened but didn't scroll and tap 2 scrolled. Fix: open FIRST,
  // then scrollIntoView() inside one requestAnimationFrame so the expanded DETAILS
  // layout is stable before the browser computes the scroll target position.
  // Single rAF is sufficient — if a future iOS regression appears, escalate to
  // double-rAF: requestAnimationFrame(() => requestAnimationFrame(() => scroll...)).
  navItems.forEach(item => {
    item.addEventListener("click", (e) => {
      e.preventDefault();
      const sectionId = item.dataset.section;
      const el = document.getElementById(sectionId);
      if (!el) return;
      if (el.tagName === "DETAILS" && !el.open) el.open = true;
      // Highlight the tapped tab now and hold it while the smooth scroll runs: the last
      // section (Info) sits at the page bottom and can never reach the scrollspy line.
      navLockedUntil = Date.now() + 1200;
      setActiveNav(sectionId);
      requestAnimationFrame(() => {
        el.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  });

  // Scrollspy: set active nav item as the user scrolls.
  // Strategy: last section whose top edge is ≤ (scrollY + HEADER_H + threshold).
  // requestAnimationFrame throttles scroll handler to one update per frame.
  // Read actual header height so standalone mode (taller header) is accounted for.
  const HEADER_H = document.getElementById("utility-row")?.getBoundingClientRect().height ?? 52;
  const THRESHOLD = 24; // px below header before marking a section active

  const sectionEls = NAV_SECTIONS
    .map(id => document.getElementById(id))
    .filter(Boolean);

  function updateActiveNav() {
    if (Date.now() < navLockedUntil) return;
    const scrollY = window.scrollY;
    const trigger = scrollY + HEADER_H + THRESHOLD;
    let activeId = sectionEls[0]?.id;

    for (const el of sectionEls) {
      // getBoundingClientRect().top + scrollY = element's offset from document top
      const elTop = el.getBoundingClientRect().top + scrollY;
      if (elTop <= trigger) activeId = el.id;
    }
    // At the bottom of the page the last section is the one being read, even though its top
    // can't scroll up to the trigger line.
    const atBottom = window.innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
    if (atBottom && sectionEls.length) activeId = sectionEls[sectionEls.length - 1].id;
    setActiveNav(activeId);
  }

  let ticking = false;
  window.addEventListener("scroll", () => {
    if (!ticking) {
      requestAnimationFrame(() => { updateActiveNav(); ticking = false; });
      ticking = true;
    }
  }, { passive: true });

  updateActiveNav(); // set initial state
}

// ─── PULL-TO-REFRESH — Ψ3C.2 ────────────────────────────────────────────────
//
// Gesture: touch at scrollY=0 and drag down ≥60px → call refreshData().
// iOS risk: overscroll-behavior-y:none only works Safari 16+; older iOS still
// rubber-bands. Real-device test required. Fallback: ↻ button still works.
//
// Safety rules (per spec):
//   - preventDefault() ONLY when actively pulling (deltaY > 0 AND scrollY === 0)
//   - overscroll-behavior-y:none (html.ptr-pulling class) ONLY during active pull
//   - No haptics (navigator.vibrate unreliable on iOS) — visual feedback only

function initPullToRefresh() {
  const indicator = document.getElementById("pull-indicator");
  const mainEl    = document.querySelector("main");
  if (!indicator || !mainEl) return;

  const THRESHOLD = 60; // px — minimum pull distance to trigger refresh

  let startY    = 0;
  let isPulling = false;

  function endPull(doRefresh) {
    isPulling = false;
    startY    = 0;
    document.documentElement.classList.remove("ptr-pulling");

    // Snap main back with a spring-like transition
    mainEl.style.transition = "transform 300ms ease-out";
    mainEl.style.transform  = "";
    mainEl.addEventListener("transitionend", () => { mainEl.style.transition = ""; }, { once: true });

    if (doRefresh) {
      indicator.classList.add("pull-indicator--loading");
      indicator.querySelector(".pull-icon").textContent = "↻";
      refreshData().finally(() => {
        indicator.style.opacity = "0";
        indicator.classList.remove("pull-indicator--loading", "pull-indicator--ready");
      });
    } else {
      indicator.style.opacity = "0";
      indicator.classList.remove("pull-indicator--ready");
    }
  }

  document.addEventListener("touchstart", (e) => {
    if (window.scrollY > 2) return; // only arm when at scroll top
    startY    = e.touches[0].clientY;
    isPulling = false;
  }, { passive: true });

  document.addEventListener("touchmove", (e) => {
    if (!startY) return;
    if (window.scrollY > 2) { startY = 0; return; } // scrolled away — disarm

    const deltaY = e.touches[0].clientY - startY;
    if (deltaY <= 0) {
      if (isPulling) endPull(false); // reversed direction — cancel
      return;
    }

    // Active pull: prevent native scroll/rubber-band for this gesture
    e.preventDefault();

    if (!isPulling) {
      isPulling = true;
      document.documentElement.classList.add("ptr-pulling");
    }

    // Dampen the translation: user moves 2px → content moves 1px (max 60px)
    const translatePx = Math.min(deltaY * 0.5, THRESHOLD);
    mainEl.style.transform = `translateY(${translatePx}px)`;

    const ratio = Math.min(deltaY / THRESHOLD, 1);
    indicator.style.opacity = String(ratio);

    if (ratio >= 1) {
      if (!indicator.classList.contains("pull-indicator--ready")) {
        indicator.classList.add("pull-indicator--ready");
        indicator.querySelector(".pull-icon").textContent = "↻"; // release cue
      }
    } else {
      indicator.classList.remove("pull-indicator--ready");
      indicator.querySelector(".pull-icon").textContent = "↓";
    }
  }, { passive: false }); // passive: false required to call preventDefault()

  document.addEventListener("touchend", (e) => {
    if (!isPulling) return;
    const releaseY = e.changedTouches[0]?.clientY ?? (startY + 0);
    endPull(releaseY - startY >= THRESHOLD);
  }, { passive: true });
}

// ─── SCROLL REVEALS (feel-alive pass) ──────────────────────────────────────────
// Fade/slide-in as sections enter the viewport. Progressive enhancement: elements
// only go to opacity:0 once `.reveal-armed` is added below, so a JS error or
// missing IntersectionObserver support never leaves content stuck invisible --
// see style.css's .reveal-on-scroll comment for the full contract. The hero card
// is deliberately excluded: price must render instantly, never scroll-gated.
function initScrollReveals() {
  const targets = document.querySelectorAll(".reveal-on-scroll");
  if (!targets.length || typeof IntersectionObserver === "undefined") return;

  try {
    targets.forEach((el) => el.classList.add("reveal-armed"));
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("reveal-visible");
            observer.unobserve(entry.target);
          }
        }
      },
      { rootMargin: "0px 0px -10% 0px", threshold: 0.1 },
    );
    targets.forEach((el) => observer.observe(el));
  } catch {
    // Setup failed after arming -- force visible rather than leave opacity:0 stuck.
    targets.forEach((el) => el.classList.add("reveal-visible"));
  }
}

// ─── LANGUAGE ─────────────────────────────────────────────────────────────────
// Applies the active language to every static (non-JS-rendered) string in
// index.html, driven entirely by data-i18n* attributes rather than a hardcoded
// element list — adding a new translatable static string only requires adding
// the attribute in index.html, no app.js change needed.
//   data-i18n="key"       → element.textContent = t(key)
//   data-i18n-html="key"  → element.innerHTML = t(key)   (only for strings that
//                            deliberately embed markup, e.g. <strong> in the
//                            footer/PWA-help text — every such key is a hardcoded
//                            catalogue literal, never external data, so this is
//                            XSS-safe the same way the rest of app.js's innerHTML
//                            uses already are)
//   data-i18n-attr="attr:key[,attr2:key2...]" → sets one or more attributes
function applyStaticStrings() {
  document.title = t("pageTitle");
  const metaDesc = document.querySelector('meta[name="description"]');
  if (metaDesc) metaDesc.setAttribute("content", t("pageDescription"));
  const ogDesc = document.querySelector('meta[property="og:description"]');
  if (ogDesc) ogDesc.setAttribute("content", t("pageDescription"));
  const twDesc = document.querySelector('meta[name="twitter:description"]');
  if (twDesc) twDesc.setAttribute("content", t("pageDescription"));

  document.querySelectorAll("[data-i18n]").forEach(el => {
    el.textContent = t(el.getAttribute("data-i18n"));
  });
  document.querySelectorAll("[data-i18n-html]").forEach(el => {
    el.innerHTML = t(el.getAttribute("data-i18n-html"));
  });
  document.querySelectorAll("[data-i18n-attr]").forEach(el => {
    el.getAttribute("data-i18n-attr").split(",").forEach(pair => {
      const [attr, key] = pair.split(":");
      if (attr && key) el.setAttribute(attr.trim(), t(key.trim()));
    });
  });
}

// R2 (audit 2026-09-04): firstVisitText/footerBody hand-typed "checked every
// 3 hours" as a present-tense claim that stopped being true once scheduled-
// trigger reliability degraded (docs/RUNBOOK.md). Both i18n.js entries are
// now params-taking functions rendered from data/cadence_metrics.json (the
// real median gap between successful data commits) instead of a fixed
// number. applyStaticStrings()'s generic data-i18n scan calls every key with
// no params (by design -- it doesn't know which keys need them), so it
// always renders these two with the "still loading" fallback text first;
// this function overrides them with the real numbers once the fetch
// resolves, and must be re-called after every future applyStaticStrings()
// call (i.e. on language switch too) or the override would be lost.
function renderCadenceStrings(metric) {
  // X1b (audit 2026-09-05): p90 added alongside the median -- a median
  // alone hides the tail users actually experience. Falls back to omitting
  // the worst-case clause (not a fabricated number) if an older cached
  // cadence_metrics.json predating this field is ever served.
  // 2026-10-09: the figures now come from metric.price_checks (gaps between real, successful price
  // readings), NOT the top-level data-commit gap, which is a different thing (see ml/cadence_metrics.py).
  const pc = metric && metric.price_checks;
  const params = pc && typeof pc.median_gap_hours === "number" && typeof pc.longest_gap_hours === "number"
    ? {
        hours: pc.median_gap_hours.toFixed(1),
        longestHours: pc.longest_gap_hours.toFixed(1),
        days: pc.window_days,
        asOf: String(metric.generated_at_utc || pc.as_of).slice(0, 10), // when the figures were computed
      }
    : null;
  const firstVisitEl = document.querySelector('[data-i18n="firstVisitText"]');
  if (firstVisitEl) firstVisitEl.textContent = t("firstVisitText", params);
  const footerEl = document.querySelector('[data-i18n-html="footerBody"]');
  if (footerEl) footerEl.innerHTML = t("footerBody", params);
}

// Devanagari fonts (Sans for --heading/--sans, Serif for --display), loaded
// only when Hindi is active — English users' browsers never discover either
// @font-face at all (each unicode-range only matches when a Devanagari
// character is actually painted, see style.css's TOKENS comment), so this
// only needs to add the preload <link>s so the already-scoped font-faces
// start downloading immediately instead of waiting for CSSOM+layout to
// discover them, same reasoning as the three English fonts' own preload in
// index.html. Idempotent — safe to call on every applyLanguage(), only
// inserts each once. Mirrors the same two-font preload injected synchronously
// in index.html's <head> for a first Hindi load; this is the fallback path
// for a same-session language *switch* (index.html's script only runs once,
// at initial parse, keyed off the resolved starting language).
function applyDevanagariFont() {
  if (currentLang !== "hi") return;
  const devanagariFonts = [
    ["devanagari-preload-sans", "fonts/notosans-devanagari-variable.woff2"],
    ["devanagari-preload-serif", "fonts/notoserif-devanagari-variable.woff2"],
  ];
  for (const [id, href] of devanagariFonts) {
    if (document.getElementById(id)) continue;
    const link = document.createElement("link");
    link.id = id;
    link.rel = "preload";
    link.as = "font";
    link.type = "font/woff2";
    link.href = href;
    link.crossOrigin = "anonymous";
    document.head.appendChild(link);
  }
}

// Switches language, persists it, updates <html lang>, and re-renders every
// section from already-cached state (allReadings/lastForecast/lastBacktest/
// lastDrift/lastCoverage) — no re-fetch, no reload. Safe to call before the
// first data load resolves: every render* function already degrades to its
// own empty/loading state when passed empty readings.
function applyLanguage(lang) {
  setLang(lang);
  applyStaticStrings();
  renderCadenceStrings(lastCadenceMetric); // re-apply over applyStaticStrings()'s no-params render
  applyDevanagariFont();
  renderFreshness(allReadings, lastForecast);
  renderComparisons(allReadings);
  renderHistory(allReadings);
  renderChart(allReadings, currentRange);
  renderHero(allReadings, lastForecast);
  renderStaleBanner(lastForecast, lastBandCoverage);
  renderTodaysRead(allReadings);
  renderModelSignal(lastForecast, allReadings, lastBacktest, lastCoverage, lastDrift);
  renderDriverContext(lastForecast);
  renderCalculator(allReadings, lastForecast);
  renderBillChecker();
  renderOldGold();
  renderSilver();
  renderForecastVsActual(lastBacktest);
  renderAccuracySummary(lastForecast, lastDrift);
  renderNarrowingCard();
  updateOfflineBanner();
  const toggle = document.getElementById("lang-toggle");
  if (toggle) toggle.textContent = lang === "hi" ? "EN" : "हिं"; // shows the OTHER language — tapping switches to it
}

// ─── INIT ─────────────────────────────────────────────────────────────────────

(async function init() {
  // Apply the starting language (persisted choice, or navigator.language default for a
  // first-time visitor — see getLang() in i18n.js) to every static string immediately,
  // before any data fetch. The synchronous head script in index.html already set
  // <html lang> and preloaded the Devanagari font before first paint if needed; this
  // covers the actual text content, which needs the DOM (post-parse) to exist.
  applyStaticStrings();
  applyDevanagariFont();
  const forcedLang = document.documentElement.getAttribute("data-forced-lang");
  // A visit to /hi/ is a language choice: remember it, so the root page and "How we know" follow.
  if (SUPPORTED_LANGS.includes(forcedLang)) setLang(forcedLang);
  const langToggle = document.getElementById("lang-toggle");
  if (langToggle) {
    langToggle.textContent = currentLang === "hi" ? "EN" : "हिं";
    // Switches in place on both pages (no navigation between / and hi/): the page keeps its state
    // and the live region announces the change (tests/test_narrowing_range_headless.js).
    langToggle.addEventListener("click", () => {
      applyLanguage(currentLang === "hi" ? "en" : "hi");
    });
  }

  renderNarrowingCard(); // flag narrowing_range (OFF): loading state until forecast.json resolves; no-op while off
  bindRangeToggle();
  bindKaratToggles();
  bindCalculatorInputs();
  renderBillChecker(); // flag bill_checker: no-op while off
  renderOldGold(); // flag old_gold: no-op while off
  renderSilver(); // flag silver_rate: no-op while off
  loadSilver();
  initBottomNav();
  initPullToRefresh();
  initScrollReveals();

  // Φ16-2: register offline/online listeners before data load so they catch mid-load state changes.
  window.addEventListener("offline", updateOfflineBanner);
  window.addEventListener("online", () => {
    const offlineBanner = document.getElementById("offline-banner");
    if (offlineBanner) offlineBanner.hidden = true;
    renderStaleBanner(lastForecast, lastBandCoverage); // re-evaluate stale-banner now we're connected
  });

  // Ambient header: add elevation (.scrolled → border + shadow) only when content
  // is scrolling under the header. Passive listener — no layout work on scroll.
  const appHeader = document.getElementById("utility-row");
  if (appHeader) {
    const onScroll = () => appHeader.classList.toggle("scrolled", window.scrollY > 0);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll(); // set initial state for pages loaded at non-zero scroll position
  }

  // D3: Refresh button — works in both browser and standalone mode.
  const refreshBtn = document.getElementById("refresh-btn");
  if (refreshBtn) refreshBtn.addEventListener("click", refreshData);

  // D4/D5: iOS help panel — revealed only in standalone mode.
  const helpBtn   = document.getElementById("pwa-help-btn");
  const helpPanel = document.getElementById("pwa-help-panel");
  const helpClose = document.getElementById("pwa-help-close");

  if (IS_STANDALONE) {
    if (helpBtn) {
      helpBtn.hidden = false;
      helpBtn.addEventListener("click", () => {
        if (helpPanel) helpPanel.hidden = !helpPanel.hidden;
      });
    }
    if (helpClose) {
      // ✕ sets the dismissed flag (FIX 1) — auto-open won't re-fire this session.
      // Manual ? toggle does not set the flag; only explicit dismissal does.
      helpClose.addEventListener("click", () => {
        pwaHelpDismissed = true;
        if (helpPanel) helpPanel.hidden = true;
      });
    }
  }

  // iOS Add-to-Home-Screen prompt: shown only to iOS Safari visitors not already
  // running standalone, self-dismisses permanently via localStorage (unlike the
  // pwa-help panel above, which is a per-session reminder for already-installed
  // users -- this is a one-time nudge, so it shouldn't keep coming back once
  // dismissed). Pure DOM/localStorage work, no data dependency -- runs before
  // any fetch below so it never competes with or delays the price render.
  if (IS_IOS && !IS_STANDALONE) {
    let dismissed = false;
    try {
      dismissed = localStorage.getItem(INSTALL_PROMPT_DISMISSED_KEY) === "1";
    } catch {
      // Storage access can throw (private browsing, disabled storage) -- treat
      // as not-dismissed rather than blocking the banner over a read failure.
    }
    if (!dismissed) {
      const installPanel = document.getElementById("install-prompt-panel");
      const installClose = document.getElementById("install-prompt-close");
      if (installPanel) installPanel.hidden = false;
      if (installClose) {
        installClose.addEventListener("click", () => {
          if (installPanel) installPanel.hidden = true;
          try {
            localStorage.setItem(INSTALL_PROMPT_DISMISSED_KEY, "1");
          } catch {
            // Best-effort persistence -- if storage is unavailable the banner
            // just reappears next visit, which is a degraded UX, not a bug.
          }
        });
      }
    }
  }

  // First-glance orientation strip: shown to every visitor until dismissed once
  // (same one-time-nudge localStorage pattern as the install prompt above, not
  // gated to iOS/standalone — this one's for everybody). Pure DOM/localStorage
  // work, no data dependency, runs before any fetch below for the same reason
  // the install prompt does.
  {
    let firstVisitDismissed = false;
    try {
      firstVisitDismissed = localStorage.getItem(FIRST_VISIT_DISMISSED_KEY) === "1";
    } catch {
      // Storage access can throw (private browsing, disabled storage) -- treat
      // as not-dismissed rather than blocking the strip over a read failure.
    }
    if (!firstVisitDismissed) {
      const firstVisitPanel = document.getElementById("first-visit-panel");
      const firstVisitClose = document.getElementById("first-visit-close");
      if (firstVisitPanel) firstVisitPanel.hidden = false;
      if (firstVisitClose) {
        firstVisitClose.addEventListener("click", () => {
          if (firstVisitPanel) firstVisitPanel.hidden = true;
          try {
            localStorage.setItem(FIRST_VISIT_DISMISSED_KEY, "1");
          } catch {
            // Best-effort persistence -- if storage is unavailable the strip
            // just reappears next visit, which is a degraded UX, not a bug.
          }
        });
      }
    }
  }

  // Share: ONE control, the header's share icon (GG 2026-12-26). Where the browser has the Web Share
  // API it opens the native share sheet; otherwise a small menu with WhatsApp and Copy link. All
  // three carry what the hero shows. NOT an attached image: the URL lets WhatsApp/Telegram/etc. pull
  // the live og:image preview themselves (og.html -> og.png, refreshed every cycle), which cannot go
  // stale the way an attached file would.
  let shareToastTimeout = null;
  function showToast(message) {
    const el = document.getElementById("share-toast");
    if (!el) return;
    el.textContent = message;
    el.hidden = false;
    requestAnimationFrame(() => el.classList.add("toast--visible"));
    if (shareToastTimeout) clearTimeout(shareToastTimeout);
    shareToastTimeout = setTimeout(() => {
      el.classList.remove("toast--visible");
      // same handle, so a second message during the fade cancels this hide
      shareToastTimeout = setTimeout(() => { el.hidden = true; }, 250);
    }, 2200);
  }

  // The hero's facts as message text (url optional: the Web Share API takes the link separately).
  function currentShareText(url) {
    if (!shareState) return url ? `${t("shareTextGeneric")}\n${url}` : t("shareTextGeneric");
    const { dated, ...facts } = shareState;
    return shareMessage({
      eyebrow: t("eyebrow"),
      date: dated ? fmtDateShort(new Date().toISOString(), true) : null,
      ...facts,
      url,
    });
  }

  // Strip query/hash -- this page has none that matter to a recipient, and a bare canonical URL is
  // what actually matches og:url in the OG tags.
  const shareUrl = () => `${window.location.origin}${window.location.pathname}`;
  // One cookieless analytics event per share: a path name only, no personal data. Do Not Track and
  // Global Privacy Control are respected by analyticsSend.
  const countShare = (path) => {
    if (typeof analyticsSend === "function") analyticsSend({ kind: "event", path });
  };

  const shareBtn  = document.getElementById("share-btn");
  const shareMenu = document.getElementById("share-menu");
  const shareItems = shareMenu ? [...shareMenu.querySelectorAll('[role="menuitem"]')] : [];

  function closeShareMenu({ refocus = false } = {}) {
    if (!shareMenu || shareMenu.hidden) return;
    shareMenu.hidden = true;
    shareBtn.setAttribute("aria-expanded", "false");
    if (refocus) shareBtn.focus();
  }
  function openShareMenu() {
    if (!shareMenu) return;
    shareBtn.setAttribute("aria-haspopup", "menu");
    shareBtn.setAttribute("aria-controls", "share-menu");
    shareBtn.setAttribute("aria-expanded", "true");
    shareMenu.hidden = false;
    shareItems[0]?.focus();
  }

  async function onShareClick() {
    if (typeof navigator.share !== "function") {
      if (shareMenu && !shareMenu.hidden) closeShareMenu({ refocus: true });
      else openShareMenu();
      return;
    }
    try {
      await navigator.share({ title: t("pageTitle"), text: currentShareText(null), url: shareUrl() });
      countShare("share-native");
    } catch (err) {
      // AbortError: the visitor closed the sheet without picking anything. InvalidStateError: a
      // second tap while the sheet is still open. Neither is a failure. Anything else means the sheet
      // could not be used here, so offer the menu instead of doing nothing.
      if (err.name === "AbortError" || err.name === "InvalidStateError") return;
      openShareMenu();
    }
  }

  if (shareBtn) {
    if (typeof navigator.share !== "function") {
      shareBtn.setAttribute("aria-haspopup", "menu");
      shareBtn.setAttribute("aria-controls", "share-menu");
      shareBtn.setAttribute("aria-expanded", "false");
    }
    shareBtn.addEventListener("click", onShareClick);
  }
  if (shareMenu) {
    // WAI-ARIA menu keys: arrows move (wrapping), Home/End jump, Escape closes back to the button,
    // Tab closes and moves on.
    shareMenu.addEventListener("keydown", (e) => {
      const i = shareItems.indexOf(document.activeElement);
      const n = shareItems.length;
      const to = { ArrowDown: (i + 1) % n, ArrowUp: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
      if (to !== undefined) {
        e.preventDefault();
        shareItems[to].focus();
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeShareMenu({ refocus: true });
      } else if (e.key === "Tab") {
        // Focus goes back to the button first, so Tab continues from there and never from a hidden item.
        closeShareMenu({ refocus: true });
      } else if (e.key === " " && document.activeElement?.id === "share-wa") {
        e.preventDefault(); // a link does not activate on Space by itself; a menu item must
        document.activeElement.click();
      }
    });
    document.addEventListener("pointerdown", (e) => {
      if (!document.getElementById("share-wrap")?.contains(e.target)) closeShareMenu();
    });
  }

  const waLink = document.getElementById("share-wa");
  if (waLink) {
    waLink.addEventListener("click", () => {
      // Built at click time, so it carries what is on screen now.
      waLink.href = whatsappHref(currentShareText(shareUrl()));
      countShare("share-whatsapp");
      closeShareMenu({ refocus: true });
    });
  }
  const copyBtn = document.getElementById("share-copy");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      closeShareMenu({ refocus: true });
      try {
        await navigator.clipboard.writeText(shareUrl());
        showToast(t("shareCopied"));
        countShare("share-copy");
      } catch {
        showToast(t("shareCopyFailed")); // clipboard blocked or missing: say so, never silence
      }
    });
  }

  // Kick off every data fetch immediately, in parallel — none of them has a real
  // dependency on another fetch's *result*, only on the RENDER order below. This
  // replaces what was a 3-stage serialized waterfall (prices -> forecast ->
  // {backtest,commentary,drift,coverage}, each stage starting only after the
  // previous one resolved) with one parallel batch. Combined with loadJSON's
  // LOAD_TIMEOUT_MS, this is the fix for the render-smoke "fresh-load" timeouts —
  // see docs/RUNBOOK.md's render-smoke section for the incident and diagnosis
  // (two render-blocking third-party <script> tags plus this serialized chain
  // together could exceed the smoke test's cold-load budget).
  const pricesPromise = load();
  const fcPromise = loadJSON(FORECAST_URL).catch(err => {
    if (typeof Sentry !== "undefined") Sentry.captureException(err, { extra: { url: FORECAST_URL } });
    return null;
  });
  const btPromise = loadJSON(BACKTEST_URL);
  const driftPromise = loadJSON(DRIFT_URL);
  const coveragePromise = loadJSON(COVERAGE_URL);
  const cadencePromise = loadJSON(CADENCE_URL);
  const derivedPromise = loadJSON(DERIVED_PRICES_URL).catch(() => null); // GG 4c chart series
  // Flag long_history (OFF): the monthly samples are requested only when the flag is on.
  const longHistoryPromise = longHistoryOn() ? loadJSON(LONG_HISTORY_URL).catch(() => null) : Promise.resolve(null);
  const bandCoveragePromise = loadJSON(CALIBRATION_BAND_COVERAGE_URL); // AE1: measured band coverage
  // page_v2 (item 6, flagged OFF) -- none of these five files exist on master yet; each
  // pre-catches to null exactly like fcPromise above, so a 404 never surfaces as a Sentry
  // event and every page_v2 reader sees the same "not shipped yet" null it would see once
  // these genuinely start 404ing only intermittently.
  // ADR 060 (2026-10-09): markup_today.json, next_day_range_shadow.json and
  // weekly_range_shadow_log.json are encrypted raw research records and are NOT served, so
  // they are requested only when page_v2 is on (it is off; scripts + tests/test_page_v2_inputs.py
  // refuse a flag-on build while they are encrypted). Off = no request, so no 404 in the console.
  const pv2Inputs = (url) =>
    typeof isFeatureOn === "function" && isFeatureOn("page_v2")
      ? loadJSON(url).catch(() => null)
      : Promise.resolve(null); // flags.js absent (a bare test sandbox): same as off
  const markupTodayPromise = pv2Inputs(MARKUP_TODAY_URL);
  const waitOrBuyPromise = loadJSON(WAIT_OR_BUY_TODAY_URL).catch(() => null);
  const eventWatchPromise = loadJSON(EVENT_WATCH_TODAY_URL).catch(() => null);
  const nextDayRangeShadowPromise = pv2Inputs(NEXT_DAY_RANGE_SHADOW_URL);
  const weeklyRangeShadowLogPromise = pv2Inputs(WEEKLY_RANGE_SHADOW_LOG_URL);
  // These five are only actually consumed much later (via Promise.allSettled, after
  // awaiting price+forecast and rendering the hero) — attach an inert catch to each
  // now so an early rejection (e.g. a timeout firing while we're still waiting on
  // prices) doesn't surface as a spurious unhandledrejection console error / Sentry
  // event in the meantime. Promise.allSettled below still sees the real outcome —
  // this doesn't replace the promise, just marks it handled.
  [
    btPromise, driftPromise, coveragePromise, cadencePromise, bandCoveragePromise,
    markupTodayPromise, waitOrBuyPromise, eventWatchPromise, nextDayRangeShadowPromise, weeklyRangeShadowLogPromise,
  ].forEach(p => p.catch(() => {}));

  // Load prices (critical path)
  try {
    allReadings = await pricesPromise;
  } catch (err) {
    if (typeof Sentry !== "undefined") Sentry.captureException(err, { extra: { url: DATA_URL } });
    console.error(err);
    console.warn("Could not load price data. If you just deployed, run the workflow once from the Actions tab.");
    const skelEl = document.getElementById("hero-skeleton");
    if (skelEl) skelEl.hidden = true;
    const priceEl = document.getElementById("hero-price");
    if (priceEl) { priceEl.textContent = t("errPriceUnavailable"); priceEl.hidden = false; }
    const commentaryTextEl = document.getElementById("commentary-text");
    if (commentaryTextEl) {
      commentaryTextEl.textContent = t("errCouldntLoadPrice");
      commentaryTextEl.hidden = false;
    }
    // Everything else renders from allReadings — degrade history/methodology honestly
    // too instead of leaving them on their skeleton placeholders forever.
    const historySkel = document.getElementById("history-skeleton");
    if (historySkel) historySkel.hidden = true;
    const historyBody = document.getElementById("history-body");
    if (historyBody) {
      historyBody.innerHTML = `<tr><td colspan="5" class="empty">${t("errCouldntLoadHistory")}</td></tr>`;
    }
    const methBody = document.getElementById("methodology-body");
    if (methBody) {
      methBody.innerHTML = `<p class="meth-loading">${t("errCouldntLoadMethodology")}</p>`;
    }
    // Tier 1/2 CLS fix (2026-08-10): comparison/model-signal/track-record/driver-context
    // sections no longer start `hidden` in HTML (so their skeletons/placeholders are genuinely
    // visible from page load) — renderComparisons()/renderModelSignal()/renderForecastVsActual()/
    // renderDriverContext() normally hide them on their own rare-edge fallback paths, but none
    // of those run on this total-failure path, so hide explicitly here too or they'd stay stuck
    // showing an unresolved skeleton forever.
    const comparisonSection = document.getElementById("comparison-section");
    if (comparisonSection) comparisonSection.hidden = true;
    const modelSignalSection = document.getElementById("model-signal-section");
    if (modelSignalSection) modelSignalSection.hidden = true;
    const trackRecordSection = document.getElementById("section-track-record");
    if (trackRecordSection) trackRecordSection.hidden = true;
    const driverContextSection = document.getElementById("driver-context-section");
    if (driverContextSection) driverContextSection.hidden = true;
    const narrowingCard = document.getElementById("narrowing-card"); // flag narrowing_range: never leave a loading card behind
    if (narrowingCard) narrowingCard.remove();
    updateOfflineBanner();
    return;
  }

  // Render everything that doesn't need forecast immediately. The derived series is fetched in
  // parallel with prices (null on failure) and is awaited first: comparisons and history read
  // the same series as the chart (historyRows, GG 3d).
  renderFreshness(allReadings);
  derivedSeries = await derivedPromise;
  longHistory   = await longHistoryPromise;
  renderComparisons(allReadings);
  renderHistory(allReadings);
  renderChart(allReadings, "30");

  // Await forecast, then render hero (hides skeleton, shows verdict).
  const fc = await fcPromise;
  renderFreshness(allReadings, fc); // re-render now IBJA-primary state is known
  renderHero(allReadings, fc);
  // AE1: bandCoveragePromise hasn't resolved yet at this point (still in flight,
  // awaited below with the other optional data) -- this first render's confidence
  // clause correctly omits the percentage (deriveMeasuredBandCoverage(null) is
  // null) rather than asserting anything, and gets upgraded by the second
  // renderStaleBanner() call below once lastBandCoverage is actually known.
  renderStaleBanner(fc, lastBandCoverage);
  renderTodaysRead(allReadings);
  renderModelSignal(fc, allReadings);  // first render — coverage/drift not loaded yet, reliability note uses its own fallback text
  renderDriverContext(fc);
  renderCalculator(allReadings, fc);
  lastForecast = fc;
  renderBillResults(); // no-op unless bill_checker is on
  renderOldGoldResults(); // no-op unless old_gold is on
  narrowingFc = fc;
  renderNarrowingCard();
  // Φ16-5: stagger on initial load — consistent with refreshData() behaviour
  staggerEnter([
    document.getElementById("comparison-section"),
    document.querySelector(".karat-strip"),
    document.getElementById("calculator-section"),
    document.getElementById("model-signal-section"),
    document.getElementById("driver-context-section"),
  ]);
  updateOfflineBanner(); // update offline banner text now allReadings is populated

  // Remaining optional data (already in flight above; all gracefully degrade on failure).
  const [
    bt, drift, coverage, cadence, bandCoverage,
    markupToday, waitOrBuy, eventWatch, nextDayRangeShadow, weeklyRangeShadowLog,
  ] = await Promise.allSettled([
    btPromise,
    driftPromise,
    coveragePromise,
    cadencePromise,
    bandCoveragePromise,
    markupTodayPromise,
    waitOrBuyPromise,
    eventWatchPromise,
    nextDayRangeShadowPromise,
    weeklyRangeShadowLogPromise,
  ]);

  // Report any optional-fetch failures so silent pipeline breaks surface in Sentry.
  if (typeof Sentry !== "undefined") {
    // page_v2's five fetches are pre-caught to null above (same reasoning as fcPromise), so
    // they never reach "rejected" here regardless of a genuine 404 -- intentionally excluded
    // from this Sentry sweep, which only reports promises that CAN still show "rejected".
    const optionalUrls = [
      BACKTEST_URL, DRIFT_URL, COVERAGE_URL, CADENCE_URL, CALIBRATION_BAND_COVERAGE_URL,
    ];
    [bt, drift, coverage, cadence, bandCoverage].forEach((r, i) => {
      if (r.status === "rejected") Sentry.captureException(r.reason, { extra: { url: optionalUrls[i] } });
    });
  }

  const btData = bt.status === "fulfilled" ? bt.value : null;
  lastBacktest = btData;
  lastDrift    = drift.status === "fulfilled" ? drift.value : null;
  lastCoverage = coverage.status === "fulfilled" ? coverage.value : null;
  lastCadenceMetric = cadence.status === "fulfilled" ? cadence.value : null;
  lastBandCoverage = bandCoverage.status === "fulfilled" ? bandCoverage.value : null;
  lastMarkupToday = markupToday.status === "fulfilled" ? markupToday.value : null;
  lastWaitOrBuy = waitOrBuy.status === "fulfilled" ? waitOrBuy.value : null;
  lastEventWatch = eventWatch.status === "fulfilled" ? eventWatch.value : null;
  lastNextDayRangeShadow = nextDayRangeShadow.status === "fulfilled" ? nextDayRangeShadow.value : null;
  lastWeeklyRangeShadowLog = weeklyRangeShadowLog.status === "fulfilled" ? weeklyRangeShadowLog.value : null;
  renderCadenceStrings(lastCadenceMetric); // override the "still loading" fallback with the real number
  renderModelSignal(fc, allReadings, btData, lastCoverage, lastDrift);  // re-render — coverage/drift now loaded
  // AE1 (audit 2026-09-10): reinstates the re-render G2 removed. G2 was correct
  // that calibration.json's fields drove nothing in renderStaleBanner and a
  // second render on ITS arrival was a no-op -- but that's a different file
  // from data/calibration_band_coverage.json, which now genuinely does drive
  // the confidence clause's percentage (deriveMeasuredBandCoverage above) and
  // is NOT available at the first renderStaleBanner(fc, ...) call (line
  // ~2921) since bandCoveragePromise is still in flight there. This call is
  // what upgrades the banner from "no percentage yet" to the real measured
  // figure once it lands.
  renderStaleBanner(fc, lastBandCoverage);
  renderForecastVsActual(btData);
  renderAccuracySummary(fc, lastDrift);
  // page_v2 (item 6, flagged OFF): no-op while every flag in FEATURE_FLAGS stays false --
  // see renderFlaggedFeatures()'s own comment for the full per-flag gating story.
  renderFlaggedFeatures(fc, allReadings, lastBandCoverage, {
    markupToday: lastMarkupToday,
    waitOrBuy: lastWaitOrBuy,
    eventWatch: lastEventWatch,
    nextDayRangeShadow: lastNextDayRangeShadow,
    weeklyRangeShadowLog: lastWeeklyRangeShadowLog,
  });

  // Dismiss chart callout when tapping outside the chart canvas (Φ8C'/Ψ3C.3)
  const chartCanvas = document.getElementById("chart");
  document.addEventListener("click", (e) => {
    if (chartCanvas && e.target !== chartCanvas && chartPinnedIndex !== null) {
      chartPinnedIndex = null;
      if (chart) chart.update("none");
    }
  }, { passive: true, capture: false });
})();
