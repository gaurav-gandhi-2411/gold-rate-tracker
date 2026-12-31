// flags.js — minimal feature-flag mechanism so new user-facing features can be merged OFF.
//
// FEATURE_FLAGS is the single source of truth for what ships to real visitors: every entry here
// stays false until GG deliberately flips it (and bumps service-worker.js's VERSION so the change
// actually reaches installed clients -- see the CACHE INVALIDATION CONTRACT there). A feature PR
// can land, pass CI, and merge with its code fully wired in and still show nothing to a real user,
// because the flag it's gated behind defaults off.
//
// isFeatureOn(name) also honours a `?ff=<name>[,<name>,...]` URL override, but ONLY when the page
// is being served from localhost/127.0.0.1 -- this is a LOCAL PREVIEW mechanism for GG/a reviewer
// to see an off-by-default feature before flipping the flag for everyone, never a production
// toggle. On any other host (including the live gaurav-gandhi-2411.github.io origin) the URL
// param is read but deliberately ignored, so a shared/crawled link can never turn a flag on for
// anyone else. Plain global script, no module system -- loaded before app.js (index.html) / before
// how-we-know.js (how-we-know.html), same convention i18n.js documents at its own top.
const FEATURE_FLAGS = Object.freeze({
  markup_meter: false,
  wait_or_buy: false,
  good_price_v2: false,
  event_watch: false,
  page_v2: false,
  analytics: true, // analytics.js (item 5c): ON 2026-10-09 with site code gold-rate-tracker
  // Long-term view (GG 2026-11-06; turned ON by GG's decision 2026-11-13): the chart's "All" range
  // also shows 2022 - May 2026 as monthly samples (unjoined dots, data/long_history_monthly.json).
  // Turning it off again needs a SW VERSION bump.
  long_history: true,
  // Narrowing-range card (design: docs/design/NARROWING_RANGE_CARD.md): turned on only when an
  // ADR 082 band passes its promotion rule; GG pre-approved turning it on then. Needs a SW VERSION bump.
  narrowing_range: false,
  // "How accurate is it?" under How this works: per forecast window, its live days, average miss and how often the
  // range held, from 10 live days (GG, 2026-12-30). ml/live_accuracy.py reads this same line: off, it publishes
  // nothing. OFF until GG turns it on. Needs a SW VERSION bump.
  accuracy_by_window: false,
  // Bill checker (brief B2): redoes a jeweller's bill from its own numbers. ON 2026-12-26: GG approved it
  // once GST was confirmed from official texts (docs/GST_ON_JEWELLERY.md), the Hindi was checked and it
  // was reviewed. Turning it off again needs a SW VERSION bump.
  bill_checker: true,
  // Old-gold exchange calculator (brief B3): sums only, no default deduction
  // (docs/OLD_GOLD_EXCHANGE.md). GG asked for it live on 2026-12-27, after the Hindi check and a review.
  old_gold: true,
  // Silver (brief B1; its own page, /silver/, since GG's brief of 2026-12-28): IBJA's silver 999 rate. Off, the
  // header's Gold | Silver switch goes away and the silver page shows no rate. Needs a SW VERSION bump.
  silver_rate: true,
  // The silver page's price chart. GG chose on 2026-12-28 to publish IBJA's silver history before IBJA gives
  // permission. THE TAKEDOWN SWITCH (steps in ADR 059): off, the page hides the chart and ml/silver.py, which
  // reads this same line, stops publishing the rates. Needs a SW VERSION bump.
  silver_history: true,
  // One jeweller's listed silver rate (Malabar Gold & Diamonds) above IBJA's on the silver page. OFF until GG turns
  // it on (ADR 059, addendum of 2026-12-29). ml/silver_shop.py reads this same line: off, it publishes no shop rate.
  // Needs a SW VERSION bump.
  silver_shop_price: false,
  // When Tanishq's rate has not been read for over 8 hours: another jeweller's listed 22K rate (Malabar Gold &
  // Diamonds) as the headline, with our estimate under it. OFF until GG turns it on (ADR 059, addendum of
  // 2026-12-31). ml/gold_shop.py reads this same line: off, it publishes no rate. Needs a SW VERSION bump.
  gold_shop_fallback: false,
});

// Returns true only if:
//   (a) FEATURE_FLAGS[name] === true (the real, production-honoured switch), OR
//   (b) the page is on localhost/127.0.0.1 AND the URL has ?ff=<name> (comma list allowed) --
//       local-only preview, never honoured elsewhere (see file header).
// An unknown flag name always returns false, on every host, regardless of ?ff= -- there is
// nothing to preview if it isn't a real, declared flag.
function isFeatureOn(name) {
  if (!(name in FEATURE_FLAGS)) return false;
  if (FEATURE_FLAGS[name] === true) return true;
  try {
    const host = location.hostname;
    const isLocalHost = host === "localhost" || host === "127.0.0.1";
    if (!isLocalHost) return false;
    const requested = new URLSearchParams(location.search).get("ff");
    if (!requested) return false;
    return requested.split(",").map((s) => s.trim()).includes(name);
  } catch {
    // location/URLSearchParams access failing for any reason must never turn a flag ON --
    // fail closed, same as an unknown flag name.
    return false;
  }
}
