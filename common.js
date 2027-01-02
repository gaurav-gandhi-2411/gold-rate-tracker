// common.js -- what every page of the site needs: error reporting, number and date formats, loading a data
// file, the page's own strings, the language list and the share menu. Loaded after i18n.js and before the
// page's own script (app.js: the home page; tools.js: /tools/; silver.js: /silver/).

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

// "" on the home page, else the page's folder ("tools"): <html data-page>, set by scripts/build_hi_page.py.
const PAGE = document.documentElement.getAttribute("data-page") || "";

// Where a page is in a language, from the site root: "tools/", "hi/tools/", "ta/", "".
function langPath(path, lang = currentLang) {
  return `${lang === "en" ? "" : `${lang}/`}${path}`;
}

let allReadings  = [];   // data/prices.json, oldest first
let lastForecast = null; // data/forecast.json

const fmtINR = (n) =>
  typeof n === "number"
    ? n.toLocaleString("en-IN", { maximumFractionDigits: 0 })
    : "—";

function rupee(n) {
  if (typeof n !== "number") return "—";
  return `<span class="rupee">₹</span>${fmtINR(n)}`;
}

const CALC_GST_PCT = 3; // India's GST rate on gold jewellery — matches computePurchaseCost's own default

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

// IST calendar-day key, matching dedupeByISTDay's convention.
function istDayKey(d) {
  return d.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" });
}

// Weekday name in the active UI language — e.g. "Friday" / "शुक्रवार" — via CLDR data,
// not a lookup table. Only used for display (banner/pill text); istDayKey above stays
// en-IN unconditionally since it's purely an internal grouping key, never shown.
function weekdayLong(d) {
  const locale = LOCALES[currentLang];
  return d.toLocaleDateString(locale, { weekday: "long", timeZone: "Asia/Kolkata", numberingSystem: "latn" });
}

// withYear (GG P0 2026-11-05): any list of dates that spans two calendar years must say which
// year each date is in -- "19 Jan, 13 Sept, 17 Jul" on a multi-year chart read as one year.
function fmtDateShort(iso, withYear = false) {
  const locale = LOCALES[currentLang];
  return new Intl.DateTimeFormat(locale, {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short", numberingSystem: "latn",
    ...(withYear ? { year: "numeric" } : {}),
  }).format(new Date(iso));
}

// "since yesterday", or "since 24 Dec" when the day compared with is not yesterday (a weekend, a holiday,
// a day without a reading, or a price that is itself from an earlier day). IST days. Gold and silver.
function sinceDayText(iso, nowMs = Date.now()) {
  if (istDayKey(new Date(iso)) === istDayKey(new Date(nowMs - 86_400_000))) return t("sinceYesterday");
  return t("sinceDate", { date: fmtDateShort(iso) });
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
    const ask = () => fetch(`${url}?t=${Date.now()}`, { signal: controller.signal });
    const read = async (answer) => {
      const res = await answer;
      if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
      return await res.json();
    };
    const early = window.earlyData?.[url]; // asked for in <head> (index.html), used once: a refresh asks again
    if (!early) return await read(ask());
    delete window.earlyData[url];
    // The time limit starts here, not in <head>: on a slow line the scripts alone can take longer than that.
    const limit = new Promise((_, stop) => controller.signal.addEventListener("abort", () => stop(controller.signal.reason)));
    return await Promise.race([read(early.catch(ask)), limit]);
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

// ─── CHARTS ───────────────────────────────────────────────────────────────────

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

// Chart.js comes from a third-party CDN (index.html). If that request fails -- blocked, offline,
// a CDN outage -- `Chart` is undefined and `new Chart(...)` throws. Before this guard that throw
// escaped renderChart(), which init() calls BEFORE renderHero(), so one CDN failure left the
// hero on its loading skeleton for the whole page (the render-smoke failure of 2026-09-21).
// Missing chart = hide the chart, keep every other card.
function chartLibAvailable() {
  return typeof Chart !== "undefined";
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
  const [title, description] = PAGE ? [`${PAGE}PageTitle`, `${PAGE}PageDescription`] : ["pageTitle", "pageDescription"];
  document.title = t(title);
  const metaDesc = document.querySelector('meta[name="description"]');
  if (metaDesc) metaDesc.setAttribute("content", t(description));
  const ogDesc = document.querySelector('meta[property="og:description"]');
  if (ogDesc) ogDesc.setAttribute("content", t(description));
  const twDesc = document.querySelector('meta[name="twitter:description"]');
  if (twDesc) twDesc.setAttribute("content", t(description));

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
  // Links to the site's other pages stay in the reader's language ("./" is the root page, not this one's top).
  document.querySelectorAll("[data-lang-href]").forEach(el => {
    el.setAttribute("href", langPath(el.getAttribute("data-lang-href")) || "./");
  });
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

// The header's language list. `apply` re-renders the page in a language this page has loaded.
function initLangToggle(apply) {
  const forcedLang = document.documentElement.getAttribute("data-forced-lang");
  // A visit to /hi/ is a language choice: remember it, so the root page and "How we know" follow.
  if (SUPPORTED_LANGS.includes(forcedLang)) setLang(forcedLang);
  const langToggle = document.getElementById("lang-toggle");
  if (langToggle) {
    langToggle.value = currentLang;
    // Switches in place (no navigation between / and hi/): the page keeps its state and the live
    // region announces the change (tests/test_narrowing_range_headless.js).
    langToggle.addEventListener("change", () => keepNavMark(() => apply(langToggle.value)));
  }
}

// The header's Gold | Silver links; gone while the flag silver_rate is off.
function initMetalSwitch() {
  const nav = document.getElementById("metal-switch");
  if (nav) nav.hidden = !(typeof isFeatureOn === "function" && isFeatureOn("silver_rate"));
}
initMetalSwitch();

function initHeaderShadow() {
  // Ambient header: add elevation (.scrolled → border + shadow) only when content
  // is scrolling under the header. Passive listener — no layout work on scroll.
  const appHeader = document.getElementById("utility-row");
  if (appHeader) {
    const onScroll = () => appHeader.classList.toggle("scrolled", window.scrollY > 0);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll(); // set initial state for pages loaded at non-zero scroll position
  }
}

// ─── SHARING ─────────────────────────────────────────────────────────────────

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

function initShare({ title, text }) {
  // Share: ONE control, the header's share icon (GG 2026-12-26). Where the browser has the Web Share
  // API it opens the native share sheet; otherwise a small menu with WhatsApp and Copy link. All
  // three carry what the page shows: title() and text(url), which are the page's own. NOT an attached image: the URL lets WhatsApp/Telegram/etc. pull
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
      await navigator.share({ title: title(), text: text(null), url: shareUrl() });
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
      waLink.href = whatsappHref(text(shareUrl()));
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
}

// ─── SECTION BAR (Today · Trend · History · Info) ─────────────────────────────
// Links to the page's own sections, always in view: a bar at the bottom on a phone, a small pill on a desktop
// (style.css). An item whose section is hidden is hidden too. The order of the links is the order of the page.

// Resolves once the browser has painted what is on the page now. A hidden tab paints nothing: then after 300 ms.
function afterPaint() {
  return new Promise((done) => {
    const late = setTimeout(done, 300);
    requestAnimationFrame(() => setTimeout(() => { clearTimeout(late); done(); }, 0));
  });
}

let navLockedUntil = 0;
let navKept = null; // after a language switch: the section marked before it, and where it sits on the screen

// The other language's text has another height, so a page read at its end is no longer at its end and the bar named
// another section. Keep the mark until that section moves on the screen. The browser keeps the place itself.
function keepNavMark(change) {
  const id = document.querySelector(".bottom-nav-item.active")?.dataset.section;
  change();
  const el = id && document.getElementById(id);
  if (!el || el.hidden) return;
  navKept = { el, top: el.getBoundingClientRect().top };
  updateSectionNav();
}

function setActiveNav(activeId) {
  document.querySelectorAll(".bottom-nav-item").forEach((item) => {
    const isActive = item.dataset.section === activeId;
    item.classList.toggle("active", isActive);
    if (isActive) item.setAttribute("aria-current", "location");
    else item.removeAttribute("aria-current");
  });
}

function updateSectionNav() {
  const sections = [];
  document.querySelectorAll(".bottom-nav-item").forEach((item) => {
    const el = document.getElementById(item.dataset.section);
    item.hidden = !el || el.hidden;
    if (!item.hidden) sections.push(el);
  });
  if (!sections.length || Date.now() < navLockedUntil) return;
  if (navKept) {
    // 40 px: the browser's own correction after the switch is smaller
    if (sections.includes(navKept.el) && Math.abs(navKept.el.getBoundingClientRect().top - navKept.top) <= 40) { setActiveNav(navKept.el.id); return; }
    navKept = null;
  }
  const header = document.getElementById("utility-row")?.getBoundingClientRect().height ?? 52;
  const line = header + 24; // px from the top: a section whose top is above this line is being read
  let active = sections[0];
  for (const el of sections) if (el.getBoundingClientRect().top <= line) active = el;
  // At the bottom of the page the last section is the one being read, even though its top can't reach the line.
  const room = document.documentElement.scrollHeight - window.innerHeight;
  if (room > 4 && window.scrollY >= room - 4) active = sections[sections.length - 1];
  setActiveNav(active.id);
}

function initSectionNav() {
  document.querySelectorAll(".bottom-nav-item").forEach((item) => {
    item.addEventListener("click", (e) => {
      const el = document.getElementById(item.dataset.section);
      if (!el || e.ctrlKey || e.metaKey || e.shiftKey) return;
      e.preventDefault(); // the page's <base> would send "#..." to another page
      // Open first, scroll in the next frame: on iOS the reflow of opening cancels a scroll already running.
      if (el.tagName === "DETAILS") el.open = true;
      el.classList.remove("reveal-armed"); // not yet faded in, it still sits 16px low and would end under the header
      // Hold the tapped item while the smooth scroll runs: the last section may never reach the line.
      navLockedUntil = Date.now() + 1200;
      setActiveNav(el.id);
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      requestAnimationFrame(() => {
        el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
        // The next Tab continues from the section, and a screen reader reads on from there.
        const summary = el.tagName === "DETAILS" ? el.querySelector("summary") : null;
        if (!summary) el.setAttribute("tabindex", "-1");
        (summary || el).focus({ preventScroll: true });
      });
    });
  });
  let ticking = false;
  window.addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { updateSectionNav(); ticking = false; });
  }, { passive: true });
  afterPaint().then(updateSectionNav); // measuring now would lay the page out twice before its first figures
}
