// i18n.js — Language catalogue + translate helper (en/hi). Plain script, no module system,
// loaded before app.js so STRINGS/t()/getLang()/setLang() are ordinary globals — same
// convention app.js itself uses.
//
// Every catalogue entry is either a plain string (static, no interpolation) or a function
// `(params) => string` for anything with interpolated values OR conditional clause structure.
// Functions, not `{token}` substitution, because several English strings are built by
// conditionally appending a clause (see verdict.reasonDown/Up) or joining independent
// sentences (driver.branch1*) — Hindi needs to own the FULL sentence shape, not have an
// English-ordered template with numbers dropped in. A naive placeholder-replacer can't
// reorder clauses; a function can.
//
// Numbers/dates arrive PRE-FORMATTED (via the lang-aware fmtINR/fmtRelative/fmtDate/fmtIST
// in app.js) — this file only owns grammar and word order, never digit formatting itself.

const LANG_STORAGE_KEY = "lang";
const SUPPORTED_LANGS = ["en", "hi"];
// How dates and times are written in each language.
const LOCALES = { en: "en-IN", hi: "hi-IN" };

// Converts a measured percentage into an honest "N times out of 10" phrase for
// plain-language surfaces (main page). Always FLOORS, never rounds up, so the
// claim can't overstate accuracy -- 78% becomes "about 7 times out of 10", not 8
// (docs/PLAIN_LANGUAGE_AUDIT.md). Language-aware (2026-10): in Hindi it returns the
// matching Hindi phrase, so a Hindi sentence never carries an English fragment
// (pv2ConfidenceNote/pv2RangeOddsClause already interpolated this into hi text).
// The exact percentage/sample-size this rounds away is not lost -- it's preserved,
// unrounded, on how-we-know.html (how-we-know-strings.js's methAccurateP2/
// methBandAccuracy* keys read the same source data).
function fractionOutOf10Phrase(pct, forceLang) {
  const n = Math.max(0, Math.min(10, Math.floor(pct / 10)));
  // currentLang is a `let` declared further down this file; this only runs at call time.
  if (forceLang !== "en" && typeof currentLang !== "undefined" && currentLang === "hi") {
    if (n === 0) return "10 में से 1 बार भी नहीं";
    return `लगभग 10 में से ${n} बार`;
  }
  if (n === 0) return "less than 1 time out of 10";
  if (n === 1) return "about 1 time out of 10";
  return `about ${n} times out of 10`;
}

// Formats a p-value for display without ever printing "0.0000" -- a p-value that
// rounds to zero at the shown precision reads as "exactly zero" (a misreading of
// what the statistic means; it's never literally 0), not "very small". Returns
// { op, text } rather than one joined string because the caller's template needs
// to render "=" vs "<" as its own HTML-entity-spaced token (e.g.
// `p&thinsp;${op}&thinsp;${text}`) -- see how-we-know.js's use of this.
// op is "&lt;" (HTML-entity, since callers innerHTML the result) whenever value
// rounds to 0 at `decimals` places; "=" otherwise. text is always `decimals`
// digits after the point. Returns null for a non-finite/missing value so callers
// can fall back to their own placeholder the same way they already do for a null
// input p-value.
function formatPValue(value, decimals = 4) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const smallestRepresentable = Math.pow(10, -decimals);
  if (Math.abs(value) < smallestRepresentable / 2) {
    return { op: "&lt;", text: smallestRepresentable.toFixed(decimals) };
  }
  return { op: "=", text: value.toFixed(decimals) };
}

// G4 (2026-09-25): every accuracy/coverage claim on the page must be HIDDEN,
// never shown with a stale or defaulted number, once its own measurement is
// older than CLAIM_MAX_AGE_DAYS (rule 98a: fail closed, not open). This
// generalizes the pattern app.js's deriveMeasuredBandCoverage introduced for
// data/calibration_band_coverage.json alone (AE1, 2026-09-10) into one shared
// check every claim family uses (band coverage, model-signal reliability note,
// how-we-know.html's coverage/backtest sections, the track-record chart).
// Defined here rather than in app.js because how-we-know.html loads i18n.js
// but NOT app.js (see how-we-know.js's own header comment for why it's a
// separate script) — this is the one file both pages already share.
// A missing/unparseable/future-dated timestamp is NOT fresh, same as a
// too-old one: a clock skew or a malformed field is exactly the kind of
// "couldn't verify" case rule 98a says must deny, not silently pass.
const CLAIM_MAX_AGE_DAYS = 14;

function isMeasurementFresh(isoTimestamp, nowMs = Date.now(), maxAgeDays = CLAIM_MAX_AGE_DAYS) {
  if (typeof isoTimestamp !== "string") return false;
  const generatedMs = Date.parse(isoTimestamp);
  if (Number.isNaN(generatedMs)) return false;
  const ageDays = (nowMs - generatedMs) / 86_400_000;
  return ageDays >= 0 && ageDays <= maxAgeDays;
}

// The one answer, for every page, to "is the direction signal on?" (GG brief, 2026-11-02).
// The main page shows the next official rate's likely direction only while ml/inference.py
// publishes next_fix.direction.show === true: the model's test passed AND GG's promotion record
// exists (approved 2026-10-02) AND the model is in "after_us_close" mode, i.e. from the US close
// until India's next morning rate. In the two hold modes ("after_morning_rate",
// "after_afternoon_rate") the estimate is India's latest official rate held as it is, and there is
// no direction. So the signal is approved and goes on and off about twice a day.
// on:     the main page shows the direction now: next_fix active, show === true, a probability
//         that is a finite number in [0, 1], a price range to show it under (app.js shows the
//         direction inside the range line), and forecast.json fresh by isMeasurementFresh.
// hold:   not on because the model is holding India's latest official rate in the normal
//         off-hours way, so the direction comes back after the next US close. Not hold when
//         ml/nextfix.py fell back to the hold for another reason: the model demoted (ADR 068,
//         sticky) or the leak guard found a violation. Off for any other reason (inactive, out
//         of date, no range) is not hold either.
// record: the model's test on past days it had not seen, or null: n, right, upRight (counts from
//         the published accuracies), passed (its test passed) and nForward (how many of the n were
//         calls made at the time; null when not published).
function directionSignalState(fc, nowMs = Date.now()) {
  const nf = fc?.next_fix;
  const tr = nf?.track_record;
  const record = tr && Number.isInteger(tr.n) && tr.n > 0
    && Number.isFinite(tr.direction_accuracy) && Number.isFinite(tr.always_up_accuracy)
    ? {
      n: tr.n,
      right: Math.round(tr.direction_accuracy * tr.n),
      upRight: Math.round(tr.always_up_accuracy * tr.n),
      passed: tr.direction_gate_ship === true,
      nForward: Number.isInteger(tr.n_forward) && tr.n_forward >= 0 && tr.n_forward <= tr.n
        ? tr.n_forward : null,
    }
    : null;
  const p = nf?.direction?.probability;
  const lo = fc?.headline?.lower ?? fc?.lower;
  const hi = fc?.headline?.upper ?? fc?.upper;
  const on = nf?.active === true && nf.direction?.show === true
    && Number.isFinite(p) && p >= 0 && p <= 1
    && typeof lo === "number" && typeof hi === "number"
    && isMeasurementFresh(fc?.predicted_at, nowMs);
  const hold = !on && nf?.active === true && isMeasurementFresh(fc?.predicted_at, nowMs)
    && (nf.mode === "after_morning_rate" || nf.mode === "after_afternoon_rate")
    && nf.demotion?.demoted !== true
    && !(Array.isArray(nf.leak_guard?.violations) && nf.leak_guard.violations.length > 0);
  return { on, hold, record };
}

// True while the evening model is switched off (ADR 068) and the range shown is the latest rate held instead.
// next_fix.hourly_live is there only in the two daytime windows, whose forecast is another one and stays on.
function eveningForecastOff(nf) {
  return nf?.active === true && nf.demotion?.demoted === true && nf.mode === "after_afternoon_rate"
    && !nf.hourly_live;
}

const STRINGS = {
  en: {
    // ── Static shell (index.html) ──────────────────────────────────────────────
    pageTitle: "Gold Rate Today · Is it a good price?",
    // U1 audit (2026-09-23): was "an IBJA-calibrated estimate" -- "calibrated" is
    // jargon a general buyer wouldn't parse. IBJA itself gets its one plain-words
    // explanation in footerBody below; this short meta description just says what
    // the number IS without needing to re-explain the acronym here too.
    pageDescription: "22K gold rate — closely matched to real shop prices, compared with Tanishq's listed rate when reachable. See if today's price is high or low compared to recent weeks.",
    karatToggleAriaLabel: "Gold purity",
    perGram: "per gram",
    appTitle: "Gold Tracker",
    refreshLabel: "Refresh data",
    pwaHelpBtnLabel: "About auto-refresh on iPhone",
    pwaHelpBtnTitle: "About auto-refresh",
    pwaHelpPanelText: 'iOS limits how often home-screen apps update in the background. Tap <strong>↻</strong> to get the latest prices. If prices remain stuck, open the App Switcher (swipe up and hold), then swipe this app away and reopen from Home Screen — that forces a full reload.',
    dismissLabel: "Dismiss",
    installPromptText: 'Add this to your Home Screen for quicker access: tap <strong>Share</strong>, then <strong>Add to Home Screen</strong>.',
    // R2 (audit 2026-09-04): was a hand-typed "checked every 3 hours" claim
    // that stopped being true once scheduled-trigger reliability degraded
    // (docs/RUNBOOK.md). params is null until data/cadence_metrics.json
    // resolves (app.js's renderCadenceStrings) — the fallback branch never
    // states a specific number it can't back up. X1b (audit 2026-09-05):
    // added the p90 worst-case alongside the median -- the median alone
    // hides the tail a real visitor can land on.
    // U1 audit (2026-09-23): dropped the literal "n=${params.n}" clause -- a
    // banned pattern (docs/PLAIN_LANGUAGE_AUDIT.md). The hours/worst-case/as-of
    // figures it sat next to are unaffected and stay in place.
    firstVisitText: (params) => params
      ? `The price of 22K gold in shops: Tanishq's listed rate is typically read every ${params.hours}h (longest wait in the last ${params.days} days, counting any wait still going: ${params.longestHours}h; computed ${params.asOf}) and our figure is compared with it when possible. We always say plainly when a price is an estimate.`
      : "The price of 22K gold in shops, checked on a regular schedule and compared with Tanishq's listed rate when possible. We always say plainly when a price is an estimate.",
    shareLabel: "Share",
    shareTextWithPrice: ({ price }) => `Today's 22K gold price is ₹${price}/gram — check Gold Tracker`,
    shareTextGeneric: "Check today's gold price on Gold Tracker",
    shareCopied: "Link copied!",
    shareCopyLink: "Copy link",
    shareCopyFailed: "Could not copy the link",
    heroAriaLabel: "Current 22K gold price and buying verdict",
    eyebrow: "22K gold · per gram",
    sinceYesterday: "since yesterday",
    sinceDate: ({ date }) => `since ${date}`,
    sparklineLabelLeft: "7 days",
    comparisonAriaLabel: "How today's price compares to recent averages",
    cmpHeading7d: "vs 7-day avg",
    cmpHeading30d: "vs 30-day avg",
    cmpHeadingFloor: "30-day floor",
    karatAriaLabel: "24K and 18K gold prices",
    karatLabel24: "24 KT",
    karatLabel18: "18 KT",
    karatSub24: "per gram · 99.9% pure",
    karatSub18: "per gram · 75% pure",

    // ── Purchase calculator ─────────────────────────────────────────────────────
    calcAriaLabel: "Purchase cost calculator",
    calcHeading: "How much would you pay?",
    calcGramsLabel: "Grams",
    calcGramsAriaLabel: "Quantity in grams",
    calcPresetsLegend: "Jewellery type",
    calcPresetCoins: "Coins & plain chains",
    calcPresetCoinsRange: "3–8% of gold value, typically 5%",
    calcPresetPlain: "Plain bangles & rings",
    calcPresetPlainRange: "8–12% of gold value, typically 10%",
    calcPresetIntricate: "Intricate or antique designs",
    calcPresetIntricateRange: "15–25% of gold value, typically 20%",
    calcPresetCustom: "Custom",
    calcPresetCustomHint: "Know your jeweller's exact rate? Enter it below.",
    calcMakingModePct: "% of gold value",
    calcMakingModePerGram: "₹ per gram",
    calcCustomValueLabel: "Making charge",
    calcCustomInvalid: "Enter a making charge of 0 or more.",
    calcKaratLabel22: "22 KT",
    calcRowGoldValue: "Gold value",
    calcRowMaking: "Making charge",
    calcRowMakingWithPct: ({ pct }) => `Making charge (${pct}%)`,
    calcRowGst: ({ pct }) => `GST (${pct}%)`,
    calcRowTotal: "Total",
    calcRangeLabel: ({ range }) => `Range ${range}`,
    calcOtherKaratsRange: ({ k24, k18 }) => `24 KT: ${k24} · 18 KT: ${k18}`,
    calcRateUsedIbja: ({ rate }) => `Rate used: 22K ₹${rate}/g — our estimate`,
    calcRateUsedFusion: ({ rate }) => `Rate used: 22K ₹${rate}/g — market-consensus estimate`,
    // ADR 059 P2: dated -- on a stale Tanishq path this figure can be days old.
    calcRateUsedTanishq: ({ rate, date }) => `Rate used: 22K ₹${rate}/g — Tanishq's listed rate on ${date}`,
    calcEstimatedNote: "Today's price is an estimate, so this total is too.",
    calcStaleNote: ({ rel }) => `Uses the last confirmed price, from ${rel}.`,
    calcEstimateStoresVary: "Estimate — stores vary.",
    calcDisclaimer:
      "Your jeweller's bill will differ — hallmarking (HUID) fees, stones, wastage and store pricing aren't included.",
    calcEmptyState: "Enter a quantity to see the cost.",

    // ── Bill checker (flag bill_checker). The GST wording is quoted in docs/GST_ON_JEWELLERY.md; do not
    // state another rate here without an official source. ─────────────────────────────────────────
    billHeading: "Check a jeweller's bill",
    billIntro: "Copy the numbers from your bill. We redo the sum and compare the gold rate with ours. Nothing you type leaves your device.",
    billKaratLabel: "Purity",
    billKaratOption: ({ karat }) => `${karat}K`,
    billGramsLabel: "Gold weight (grams)",
    billRateLabel: "Gold rate on the bill (₹ per gram)",
    billMakingUnitLabel: "How making is charged",
    billMakingUnitTotal: "₹ in total",
    billStonesLabel: "Stones set in the piece (₹)",
    billOtherLabel: "Hallmarking and other charges (₹)",
    billOtherGstLabel: "GST on these other charges",
    billOtherGstWith: "3%, with the rest of the bill",
    billOtherGstOwn: "Already in the amount I typed",
    billStonesRow: "Stones",
    billOtherRow: "Hallmarking and other charges",
    billOtherRowOwnGst: "Hallmarking and other charges, GST included",
    billTotalLabel: "Total on the bill (₹)",
    billEmpty: "Enter the weight, gold rate, making charge and total from the bill.",
    billInvalid: "Check the marked number: weight, rate and total must be above 0, and charges 0 or more.",
    billRecomputed: "Our total",
    billAddsUp: ({ tol }) => `The bill adds up (within ₹${tol}).`,
    billHigher: ({ gap }) => `The bill is ₹${gap} more than its own numbers add up to. It may include a charge you have not typed in.`,
    billMakingAt5: "The extra matches 5% GST on the making charge instead of 3%. The tax department's answer is 3% on the whole jewellery value, even when making is shown separately.",
    billLower: ({ gap }) => `The bill is ₹${gap} less than its own numbers add up to. There may be a discount.`,
    billRefEstimate: "our estimate for today",
    billRefTanishq: ({ date }) => `Tanishq's listed rate on ${date}`,
    billRateSame: ({ karat, rate, source }) => `Gold rate: the same as ${source} for ${karat}K, ₹${rate} per gram.`,
    billRateHigher: ({ karat, rate, diff, pct, source }) => `Gold rate: ₹${diff} per gram (${pct}%) above ${source} for ${karat}K, ₹${rate} per gram.`,
    billRateLower: ({ karat, rate, diff, pct, source }) => `Gold rate: ₹${diff} per gram (${pct}%) below ${source} for ${karat}K, ₹${rate} per gram.`,
    billRateUnknown: ({ karat }) => `We have no ${karat}K rate to compare with right now.`,
    billMakingNote: ({ pct }) => `Making charge: ${pct}% of the gold value. The usual ranges by type of jewellery are under "How much would you pay?" on the gold rate page.`,

    // ── The page /tools/ (tools.js) and the links to it ──
    toolsPageTitle: "Check a gold bill or an old-gold exchange",
    toolsPageDescription: "Two free calculators for buying gold jewellery: redo a jeweller's bill with 3% GST, and see what old gold comes to in an exchange. Nothing you type leaves your device.",
    toolsHeading: "Check a bill, or an old-gold exchange",
    toolsBack: "Today's gold rate",
    toolLinksAriaLabel: "More for a purchase",

    billDisclaimer: "Stores set their own rates, and rates change through the day, so compare with the day of the bill.",
    billGstNote: () => `GST on finished jewellery is 3% of its whole value, even when making is shown separately (<a href="https://www.gstcouncil.gov.in/sites/default/files/2024-02/sectoral-fq-gems-jewellery.pdf" target="_blank" rel="noopener">tax department's FAQ, question 7</a>). Bills differ on hallmarking, so choose how yours shows it.`,
    billScope: "This is for finished jewellery you buy. It does not cover loose stones, or making charged on gold you bring yourself. If old gold was taken off the bill, type the total before that.",

    // ── Old-gold exchange (flag old_gold). The figures and the GST wording are quoted in
    // docs/OLD_GOLD_EXCHANGE.md; do not state another deduction here without a source. ──────────────
    oldGoldHeading: "What is old gold worth in an exchange?",
    oldGoldIntro: "Type the weight and purity of your old gold. We work out its value and, if you add a new piece, what is left to pay. Nothing you type leaves your device.",
    oldGoldKaratLabel: "Purity the shop measured",
    oldGoldGramsLabel: "Gold weight without stones (grams)",
    oldGoldRateLabel: "Shop's rate for old gold (₹ per gram), if you know it",
    oldGoldCutLabel: "Shop's deduction (%)",
    oldGoldCutHint: "What your shop takes off. Type 0 if it takes off nothing.",
    oldGoldNewLabel: "New piece: price without the exchange, before GST (₹), optional",
    oldGoldEmpty: "Enter the weight of the old gold.",
    oldGoldNoRate: ({ karat }) => `We have no ${karat}K rate right now. Type the shop's rate.`,
    oldGoldInvalid: "Check the marked number: weight and rate must be above 0, the deduction 0 to 100, and the price 0 or more.",
    oldGoldFull: "Value before any deduction",
    oldGoldNeedCut: "Type the shop's deduction to see the value after it.",
    oldGoldCutRow: ({ pct }) => `Deduction (${pct}%)`,
    oldGoldWorth: "Value of your old gold",
    oldGoldNewRow: "New piece",
    oldGoldGstRow: ({ pct }) => `GST on the new piece (${pct}%)`,
    oldGoldPay: "Left to pay",
    oldGoldLeftOver: "Old gold value left over",
    oldGoldOwnRate: ({ rate }) => `Uses the rate you typed, ₹${rate} per gram.`,
    oldGoldPageRate: ({ karat, rate, source }) => `Uses ${source} for ${karat}K, ₹${rate} per gram. A shop's rate for old gold can be different.`,
    oldGoldExamples: () => `Two published examples, not a norm: in October 2025 Tanishq advertised <a href="https://www.tata.com/newsroom/business/tanishq-festive-season-gold" target="_blank" rel="noopener">0% for a limited time</a>, and a <a href="https://newsable.asianetnews.com/gallery/business/how-to-avoid-hidden-charges-when-exchanging-old-gold-jewelry-g3ciiex" target="_blank" rel="noopener">news report of 22 April 2026</a> said jewellers might take off 2 to 4% of the weight. Your shop's deduction can be different.`,
    oldGoldGstNote: () => `GST is counted here on the full price of the new piece, not on the difference. That is our reading of the phone example in the <a href="https://cbic-gst.gov.in/pdf/01062021-CGST-Rules-2017-Part-A-Rules.pdf" target="_blank" rel="noopener">GST rules (rule 27)</a>.`,
    oldGoldScope: "The value changes with the purity, so use the one the shop measured. Stones and any other fee the shop charges are not included.",

    // ── Silver rate (flag silver_rate). A published rate only: no forecast and no advice.
    silverHeading: "Silver rate",
    silverSource: "Silver 999, from IBJA, the jewellers' association whose gold rates we also use. Without GST.",
    silverPerKg: "per kg",
    silverSmall: ({ ten, one }) => `₹${ten} per 10 g · ₹${one} per gram`,
    silverWhenAm: ({ date }) => `Morning rate of ${date}`,
    silverWhenPm: ({ date }) => `Afternoon rate of ${date}`,
    // {since} is sinceYesterday or sinceDate
    silverUp: ({ delta, pct, since }) => `↑ ₹${delta} per kg (${pct}%) ${since}`,
    silverDown: ({ delta, pct, since }) => `↓ ₹${delta} per kg (${pct}%) ${since}`,
    silverSame: ({ since }) => `No change ${since}`,
    silverLatest: "This is the latest rate we have. IBJA publishes none on weekends and holidays.",
    silverOld: ({ days }) => `This rate is ${days} days old, so it may be out of date.`,
    silverScope: "A shop's price can be different: GST and any making charge come on top. We are testing a silver forecast. We will show it only if it does better than \"no change\" on new days.",
    silverError: "We can't show the silver rate right now.",
    silverPageTitle: "Silver rate today in India, per kg and per gram",
    silverPageDescription: "Today's silver rate from IBJA for 1 kg, 10 g and 1 gram of 999 silver, its change since the previous day, a price chart and a cost calculator.",
    metalSwitchLabel: "Gold or silver",
    metalGold: "Gold",
    metalSilver: "Silver",
    silverToday: "Today's rate",
    silverChartLabel: "Silver price chart",
    silverChartNote: "IBJA's afternoon rate, ₹ per kg, without GST.",
    silverChartFrom: ({ date }) => `Our rates start on ${date}.`,
    silverChartError: "We can't show the chart right now.",
    silverShopHeading: "Shop price",
    silverShopPerG: "per gram",
    silverShopSmall: ({ ten, kg }) => `₹${ten} per 10 g · ₹${kg} per kg`,
    silverShopSource: ({ date }) => `Malabar Gold & Diamonds' listed rate for 999 silver on ${date}. Other shops can list a different rate.`,
    silverShopGst: "The listing does not say whether GST is included.",
    silverShopToday: "Today's rate.",
    silverShopLatest: "The latest rate we have read.",
    silverRefHeading: "Official reference rate",
    silverCmpBelow: "below the average",
    silverCmpAbove: "above the average",
    silverCmpAt: "same as the average",
    silverCmpLow: ({ date }) => `above the rate of ${date}`,
    silverCmpAtLow: "the lowest of these 30 days",
    silverCmpNote: ({ date }) => `Compares the afternoon rate of ${date}, ₹ per kg, with the last 7 and 30 days.`,
    silverWeekUp: ({ delta, pct, from, to, d1, d2 }) => `Over the last week silver rose by ₹${delta} per kg (${pct}%), from ₹${from} on ${d1} to ₹${to} on ${d2}.`,
    silverWeekDown: ({ delta, pct, from, to, d1, d2 }) => `Over the last week silver fell by ₹${delta} per kg (${pct}%), from ₹${from} on ${d1} to ₹${to} on ${d2}.`,
    silverWeekSame: ({ to, d1, d2 }) => `Silver is at the same rate as a week ago: ₹${to} per kg on ${d1} and on ${d2}.`,
    silverMovUsdUp: ({ d1, d2, pct }) => `From ${d1} to ${d2}, the world price of silver in dollars rose by ${pct}%.`,
    silverMovUsdDown: ({ d1, d2, pct }) => `From ${d1} to ${d2}, the world price of silver in dollars fell by ${pct}%.`,
    silverMovUsdSame: ({ d1, d2 }) => `From ${d1} to ${d2}, the world price of silver in dollars did not change.`,
    silverMovInrWeak: ({ pct }) => `The rupee weakened by ${pct}% against the dollar, which adds to the price in India.`,
    silverMovInrStrong: ({ pct }) => `The rupee strengthened by ${pct}% against the dollar, which takes something off the price in India.`,
    silverMovInrSame: "The rupee did not change against the dollar.",
    silverMovIbja: ({ change }) => `IBJA's silver rate changed by ${change} in the same time.`,
    silverMovNote: "World price: silver futures in New York (COMEX), at the time of IBJA's afternoon rate.",
    silverPurity999: "999 (99.9% pure)",
    silverPurity925: "925 (92.5% pure)",
    silverMakingPct: "% of silver value",
    silverMakingInvalid: ({ max }) => `Enter a making charge from 0 to ${max}.`,
    silverCalcMetal: ({ grams, purity }) => `Silver ${purity}, ${grams} g`,
    silverCalcNote: "At IBJA's rate. GST is 3% on the silver and the making charge together. A shop can add its own margin. Leave the making charge empty if there is none.",
    silverFactsHeading: "About this rate",
    silverFact999: "999 silver is 99.9% pure. This is a rate for the metal, not the price of a coin or an ornament in a shop.",
    silverFact925: "Many silver ornaments are 925, which is 92.5% pure, so each gram holds less silver.",
    silverFactDays: "IBJA publishes a morning and an afternoon rate, Monday to Friday, except on holidays. The chart, the table and the comparisons use the afternoon rate. We never fill in a day that has no rate.",
    silverFactCheck: "We read IBJA's page several times a day. A rate that moves more than 15% in one step is shown only after the rate of a later day confirms it.",

    commentaryAriaLabel: "Market commentary",
    todaysReadEyebrow: "Today's read",
    modelSignalAriaLabel: "How today's price compares to recent history",
    goodPriceHeading: "How today's price compares",
    driverAriaLabel: "What is driving gold prices",
    driverHeading: "What's moving the price?",
    chartAriaLabel: "Price trend chart",
    priceTrendHeading: "Price trend",
    rangeToggleAriaLabel: "Chart time range",
    rangeAll: "All",
    sectionKaratNote: "22K · per gram",
    chartCanvasAriaLabel: "Gold price trend chart",
    historyAriaLabel: "Price history",
    historyHeading: "History",
    thWhen: "When",
    thDelta: "Change",
    loadingText: "Loading…",
    historyCardsAriaLabel: "Price readings",
    trackRecordAriaLabel: "How far the estimate was from the official rate each day, in a test on past days",
    trackRecordHeading: "A test on past days",
    // B2 (2026-11-01): the re-run/live split was a hand-typed date ("Days before 7 October"),
    // wrong once a later day (14 October) was itself a re-run, and stale once the 30-day window
    // moves past it. renderForecastVsActual() now passes the counts of the days on the chart
    // (retro flag from data/backtest.json's p3_past_errors.rows); with no counts (the static
    // data-i18n pass) the sentence names no number.
    trackRecordCaption: ({ retro, live } = {}) => {
      const ok = Number.isInteger(retro) && Number.isInteger(live) && retro + live > 0;
      const split = !ok
        ? "Some days are the same method run again on past data; the others are estimates made at the time."
        : live === 0
          ? `All ${retro} days are the same method run again on past data.`
          : retro === 0
            ? `All ${live} days are estimates made at the time.`
            : `${retro} of these ${retro + live} days ${retro === 1 ? "is" : "are"} the same method run again on past data; `
              + (live === 1 ? "the other one is an estimate made at the time." : `the other ${live} are estimates made at the time.`);
      return "In a test on past days: how far the estimate of the next official rate was from the rate that followed, each day, in ₹ per gram. Above the line means the estimate was too high, below the line too low. A filled dot means the official rate landed inside the estimate's range; a hollow diamond means it fell outside. " + split + " This is a look back, not today's estimate.";
    },
    trackRecordChartAriaLabel: "Daily gap between the estimate and the official rate in a test on past days, with marks for days inside or outside the range",
    methodologySummary: "How this works",
    // U1 audit (2026-09-23): "calibrate it to match" -> "adjust it to match" (no
    // jargon), and IBJA now gets its one plain-words explanation right here, the
    // single most prominent explanatory sentence on the page (U1's "explained
    // once, or avoided" rule) -- short mentions elsewhere (e.g. calcRateUsedIbja's
    // "IBJA-based estimate") rely on this one. Also dropped the literal
    // "n=${params.n}" clause below (same fix as firstVisitText above).
    footerBody: (params) => `Prices come from <a href="https://ibjarates.com/" target="_blank" rel="noopener">IBJA</a>, India's official daily gold rate, adjusted to match shop prices, and from <a href="https://www.tanishq.co.in/gold-rate.html?lang=en_IN" target="_blank" rel="noopener">Tanishq</a>'s listed rate when available.`,
    noScriptNote: "Please turn on JavaScript: this page cannot show the rates without it.",
    footerMuted: "Not financial advice. Rates are indicative.",
    // Shown only while visit counting is on (analytics.js adds it to the footer). English only: Hindi falls back to this
    // through t() (no Hindi key on purpose; do not machine-translate it).
    privacyNote: "We count visits to this page. The count uses no cookies and stores nothing in your browser. Each visit is counted once, with which page was opened (and whether it was opened from the installed app), your browser's language setting, the website you came from, and the hour. If you use the share button, that is counted too, with only which way of sharing was used. GoatCounter, the free service that keeps the counts, says it does not store your internet address or your full browser details: it uses them only in memory, for up to 8 hours, so that one visit to a page is not counted twice. Nothing is sent, and nothing is counted, if your browser sends a Do Not Track or Global Privacy Control signal.",
    bottomNavAriaLabel: "Page sections",
    navHome: "Today",
    navTrend: "Trend",
    navHistory: "History",
    navInfo: "Info",
    langToggleAriaLabel: "Switch language",
    themeToLight: "Switch to light mode",
    themeToDark: "Switch to dark mode",

    // ── Verdict (computeVerdict) ────────────────────────────────────────────────
    verdictHeadlineUnknown: "Not enough data yet",
    verdictReasonUnknown: "Check back once we've collected a few more readings.",
    verdictHeadlineDown: "Getting cheaper this week",
    verdictHeadlineUp: "Getting pricier this week",
    verdictHeadlineFlat: "Steady this week",
    verdictReasonDown: ({ delta, avgDelta }) =>
      avgDelta != null
        ? `Down ₹${delta} this week, and ₹${avgDelta} below the usual price for the month.`
        : `Down ₹${delta} this week.`,
    verdictReasonUp: ({ delta, avgDelta }) =>
      avgDelta != null
        ? `Up ₹${delta} this week, and ₹${avgDelta} above the usual price for the month.`
        : `Up ₹${delta} this week.`,
    verdictReasonFlatBarely: "Barely moved this week.",
    verdictReasonFlatMoved: ({ dirWord, amount }) =>
      `Prices ${dirWord} ₹${amount} this week — within normal weekly movement.`,
    // Flat week, but the shop rate moved a lot since the previous day: say both, so the headline never sits beside
    // a large day move and reads as "nothing happened" (2026-12-05: +Rs.445 next to "Steady").
    // Short on purpose: it must fit one line at 390 px (tests/test_heading_room_headless.js); both numbers are in the reason.
    verdictHeadlineFlatDayMove: "Flat week, big latest change",
    verdictReasonFlatDayMove: ({ weekText, dayWord, amount, since }) =>
      `The week is little changed (${weekText}), but the shop rate ${dayWord} ₹${amount} ${since}.`,
    weekTextBarely: "barely moved",
    weekTextMoved: ({ dirWord, amount }) => `${dirWord} ₹${amount}`,
    dayWordUp: "rose",
    dayWordDown: "fell",
    dirWordUp: "edged up",
    dirWordDown: "edged down",
    dirWordUnchanged: "unchanged",
    heroFallbackReason: "Awaiting first price reading.",
    noChangeLabel: "no change",

    // ── Comparison cards ────────────────────────────────────────────────────────
    // avgLabel7d/30d are bare noun phrases (no trailing postposition) — used both
    // standalone (cmpAtAvg branch) and inside cmpCheaperThan/cmpPricierThan, which
    // supply their own comparative postposition. Distinct from cmpHeading7d/30d
    // above (the static card heading), which doesn't need to grammatically combine
    // with anything else.
    avgLabel7d: "7d avg",
    avgLabel30d: "30d avg",
    cmpCheaperThan: ({ avgLabel }) => `cheaper than ${avgLabel}`,
    cmpPricierThan: ({ avgLabel }) => `pricier than ${avgLabel}`,
    cmpAtAvg: "at avg",
    cmpNotEnoughData: "not enough data",
    cmpAtLow: "at low",
    cmpLowestPrice: "this month's lowest price",
    cmpAboveLowest: "above this month's lowest",
    // GG 2026-11-06: the cards and the week/month line are measured on the estimate series, which
    // can differ from the shop price in the headline. Say which series, with its own price and day.
    cmpBasisEstimate: ({ price, date }) => `Compared using our daily estimate from India's official gold rate (₹${price} on ${date}), not the shop price at the top.`,
    cmpBasisEstimateOnly: ({ price, date }) => `Compared using our daily estimate from India's official gold rate (₹${price} on ${date}).`,
    verdictBasisEstimate: "Measured on our daily estimate from India's official gold rate.",

    // ── Today's read (composeTodaysRead) ───────────────────────────────────────
    readNoSignals: "We don't have enough price history yet to say much about today — check back once a few more readings come in.",
    readNoTrendCheap: "Today's price is on the low side for the month.",
    readNoTrendHigh: "Today's price is on the higher side for the month.",
    readNoTrendMid: "Today's price is sitting around its usual range this month.",
    readCheapStillFalling: "Today's price is on the low side for the month, and it's still sliding — it hasn't leveled off yet.",
    readCheapSteadying: "Today's price is on the low side for the month, and it looks like it's steadying after a recent dip.",
    readHighRising: "Today's price is on the higher side for the month, and it's still climbing.",
    readHighSlowed: "Today's price is on the higher side for the month, though the climb has slowed.",
    readFalling: "Prices have eased over the past month, though today isn't especially cheap yet.",
    readRising: "Prices have climbed over the past month, though today isn't especially expensive yet.",
    readFlat: "Prices have been fairly steady this month — today sits around the usual range.",

    // ── Good-price signals ──────────────────────────────────────────────────────
    verdictLeadCheap: "You're paying less than usual this month",
    verdictLeadBelowMid: "You're paying a little less than usual this month",
    verdictLeadMid: "You're paying about the usual amount this month",
    verdictLeadHigh: "You're paying a bit more than usual this month",
    supportLine1Cheap: "Cheaper than most days this month.",
    supportLine1BelowMid: "A bit below the usual price this month.",
    supportLine1Mid: "Right around the middle for this month.",
    supportLine1High: "Pricier than most days this month.",
    // The total is official-rate (IBJA publishing) days inside the last 30 calendar days, not
    // calendar days (GG 2026-11-06).
    proofLineCheaper: ({ days, total }) => `Cheaper than on ${days} of the ${total} official-rate days in the past month.`,
    proofLinePricier: ({ days, total }) => `Pricier than on ${days} of the ${total} official-rate days in the past month.`,
    dataSuffNote: ({ n }) => `Only ${n} distinct days in the window — treat as indicative.`,
    supportLine2Below: ({ amount }) => `₹${amount} below the usual price for the month.`,
    supportLine2Above: ({ amount }) => `₹${amount} above the usual price for the month.`,
    supportLine2At: "Right at the usual price for the month.",
    divergenceNote: "(These two don't quite agree — one counts days, the other measures the actual rupee gap. We go with the day-count for the headline above.)",
    // ADR 065: the range is for the next official-rate update (it changes twice each working day).
    // The range is the next official (IBJA) rate translated to the shop-price level, not the
    // official rate itself and not a promise of the shop's next update (GG 2026-11-06).
    // 2026-12-06 (GG): "likely" implied a hit rate the live record does not support; say what it is.
    goodPriceTomorrow: ({ low, high }) => `Shop-price equivalent of the next official rate, as a range: <strong>₹${low}</strong> – <strong>₹${high}</strong>.`,
    // ADR 064: the next move's direction, only when inference's next_fix.direction.show is true.
    directionUp: ({ pct }) => `World gold prices have moved since India's last official rate was set, so the next official rate is more likely to be <strong>higher</strong> (about ${pct}% chance).`,
    directionDown: ({ pct }) => `World gold prices have moved since India's last official rate was set, so the next official rate is more likely to be <strong>lower</strong> (about ${pct}% chance).`,
    directionUnclear: () => "World gold prices have not moved enough since India's last official rate to say whether the next one will be higher or lower.",
    directionWhy: () => "India's official rate follows world gold and the rupee with a delay. We do not predict gold prices themselves.",
    // U1 audit (2026-09-23): "volatile"/"volatility" are on the banned-term list
    // (docs/PLAIN_LANGUAGE_AUDIT.md) -- reworded to "swinging"/"bouncing around",
    // same meaning, no jargon.
    volNoteElevated: ({ z }) => `Gold has been swinging more than usual lately. Over the past month, its price typically went up or down by about ₹${z} in 5 days.`,
    volNoteCalm: ({ z }) => `Gold has been steadier than usual lately. Over the past month, its price typically went up or down by about ₹${z} in 5 days.`,
    volNoteNormal: ({ z }) => `Over the past month, gold's price typically went up or down by about ₹${z} in 5 days — about as much as usual.`,
    volNoteFallback: ({ z }) => `Over the past month, gold's price typically went up or down by about ₹${z} in 5 days.`,
    weeklyMovementNote: ({ amount, pairs }) => `Looking back, gold has typically moved about ₹${amount} from one week to the next (based on ${pairs} weekly comparisons).`,
    weeklyMovementSuffAppend: ({ n }) => ` (Only ${n} distinct days in this 90-day window so far — treat as indicative.)`,

    // ── Reliability (promoted from methodology accordion) ──────────────────────
    // U1/U2 audit (2026-09-23): was "right {pct}% of the time (checked {n}
    // times)" -- a raw percentage read as a statistical claim, not a buyer-plain
    // one. fractionOutOf10Phrase floors so this never overstates (see its own
    // comment above). The exact percentage and n are not lost -- they're on
    // how-we-know.html (methAccurateP2CoveragePct), unrounded.
    reliabilityCoverage: ({ pct }) => `The real price has stayed inside the range we show ${fractionOutOf10Phrase(pct, "en")} so far.`,
    // 2026-12-06 (GG): the MEASURED live record of the shown range (forecast.json next_fix.demotion.live_monitor,
    // coverage_n_live days, coverage_live held): a count, never an implied 80% and never a re-run's rate.
    reliabilityCoverageLive: ({ k, n }) => `This range was shown live on ${n} days; the real price stayed inside it on ${k} of them.`,
    reliabilityUnknown: "Still building a track record for this — check back later.",
    eveningForecastOff: "Our evening forecast is switched off for now, because it did not pass our regular checks. Until it is back on, this range starts from India's latest official rate.",
    forecastOffShort: "This forecast is switched off for now.",
    reliabilityDriftOnTrack: "Recent accuracy has stayed in line with the historical average.",
    reliabilityDriftWatch: "Recent accuracy has drifted a bit from the historical average — we're keeping an eye on it.",
    reliabilityDriftRetrain: "Our recent estimates have been further off than usual — we're adjusting them.",

    // ── 90-day band position ────────────────────────────────────────────────────
    band90dCheaper: ({ pct, n }) => `Over the past 90 days: cheaper than ${pct}% of the ${n} days.`,
    band90dMoreExpensive: ({ pct, n }) => `Over the past 90 days: more expensive than ${pct}% of the ${n} days.`,
    band90dSuffAppend: ({ n }) => ` (Only ${n} distinct days in this window so far — treat as indicative.)`,

    // ── 30-day trend residual ───────────────────────────────────────────────────
    trendCheapStillFalling: ({ slope }) => `Cheap, but still falling — today is well below its usual trend for the month (dropping about ₹${slope} a day).`,
    trendCheapSteadying: "Cheap, and steadying — despite the recent dip, today's price is back close to its usual trend for the month.",
    trendFalling: ({ slope }) => `Prices have been slipping about ₹${slope} a day this month.`,
    trendRising: ({ slope }) => `Prices have been climbing about ₹${slope} a day this month.`,
    trendFlat: "Prices have been steady this month, close to their usual trend.",

    // ── 90-day support distance ─────────────────────────────────────────────────
    supportCheapAtSupport: ({ low, n }) => `Cheap, and sitting right at its 3-month low (₹${low}) — it hasn't dropped below this in ${n} days.`,
    supportCheapNotAtSupport: ({ pct, low }) => `Cheap, but still ${pct}% above its lowest price in 3 months (₹${low}).`,
    supportNotCheapAtSupport: ({ low }) => `Right at its lowest price in 3 months (₹${low}), even though it's not among the cheapest days this month.`,
    supportNotCheapNotAtSupport: ({ pct, low, n }) => `${pct}% above its lowest price in 3 months (₹${low}, over the last ${n} days).`,
    supportSuffAppend: ({ n }) => ` (Only ${n} distinct days in this 90-day window so far — treat as indicative.)`,

    // ── State banners ────────────────────────────────────────────────────────────
    bannerIbjaToday: "This is today's estimated price, from India's official gold rate — we couldn't check it against the shop rate just now.",
    bannerIbjaCarryForward: ({ weekday }) => `This is an estimated price, from India's official gold rate on ${weekday} (the latest one) — we couldn't check it against the shop rate just now.`,
    // 2026-12-26: while the shop rate has been unread for days, bannerTanishqLongSilent says so with
    // the real age, so "just now" is dropped rather than said next to "5d ago".
    bannerIbjaTodaySilent: "This is today's estimated price, from India's official gold rate.",
    bannerIbjaCarryForwardSilent: ({ weekday }) => `This is an estimated price, from India's official gold rate on ${weekday} (the latest one).`,
    // AE1 (audit 2026-09-10): coverage/n now come from data/calibration_band_coverage.json's
    // actual walk-forward measurement (app.js's deriveMeasuredBandCoverage), never
    // ml.calibration.NOMINAL_COVERAGE_PCT (a hardcoded design target) -- coverage/n are
    // null, not defaulted to that target, whenever no fresh measurement exists, so this
    // falls through to the amount-only clause below rather than asserting an unbacked
    // number.
    // U1/U2 audit (2026-09-23): was "...about {coverage}% of the time so far
    // (n={n} weeks measured)" -- literal "n=" is a banned pattern
    // (docs/PLAIN_LANGUAGE_AUDIT.md), and a raw percentage+sample-size clause is
    // exactly the "coverage 73% (n=63...)" shape GG's spec calls out. Reworded to
    // the same floored fraction phrase as reliabilityCoverage above; the sample
    // size (days measured; the old "weeks" was wrong, see tests/test_band_coverage_unit.py) moves
    // to how-we-know.html's "Band accuracy" section,
    // which reads the same calibration_band_coverage.json field.
    calibrationConfidenceAppend: ({ amount, coverage, n }) => coverage != null && n != null
      ? ` In a test on past days, the real price landed within about ₹${amount}/gram of this estimate ${fractionOutOf10Phrase(coverage, "en")}.`
      : ` Based on past comparisons, the real price lands within about ₹${amount}/gram of this estimate.`,
    // R3: appended only when Tanishq confirmation itself has been silent for
    // TIER_DEGRADED_THRESHOLD_H, not just this cycle -- distinct from the
    // routine (silent) ibja_calibrated case above it.
    bannerTanishqLongSilent: ({ rel }) => ` We haven't been able to read Tanishq's listed rate recently — the last successful check was ${rel}.`,
    bannerFusion: ({ sources }) => `This is an estimated price based on other jewellers' rates (${sources}) — we couldn't reach Tanishq or the official rate just now.`,
    bannerStaleConfirmed: ({ rel }) => `We couldn't get a live price update — this is the last confirmed price, from ${rel}.`,
    unknownTime: "an unknown time",
    bannerRefreshFailed: ({ rel }) => `Couldn't refresh — this is the last update, from ${rel}`,
    fusionSourceGrt: "GRT",
    fusionSourceMalabar: "Malabar",
    fusionSourceFallback: "retail consensus",

    // ── Freshness pill ───────────────────────────────────────────────────────────
    freshnessEstimated: ({ rel }) => `Estimated · ${rel}`,
    freshnessEstimatedAria: ({ rel }) => `Estimated shop price, official rate updated ${rel}`,
    freshnessAsOfClose: ({ weekday }) => `As of ${weekday} close`,
    freshnessAsOfCloseAria: ({ weekday }) => `Estimated shop price, from ${weekday}'s official rate`,
    freshnessConsensus: ({ rel }) => `Consensus estimate · ${rel}`,
    freshnessConsensusAria: ({ rel }) => `Retail consensus estimate, updated ${rel}`,
    freshnessAwaiting: "Awaiting first reading",
    freshnessNotUpdating: ({ rel }) => `Not updating · ${rel}`,
    freshnessNotUpdatingAria: ({ rel }) => `Not updating, last updated ${rel}`,
    freshnessStale: ({ rel }) => `Stale · ${rel}`,
    freshnessStaleAria: ({ rel }) => `Data stale, last updated ${rel}`,
    freshnessOkAria: ({ rel }) => `Updated ${rel}`,

    // ── Offline banner ───────────────────────────────────────────────────────────
    offlineWithTime: ({ rel }) => `You're offline — showing prices from ${rel}`,
    offlineNoData: "You're offline — no prices loaded yet",

    // ── Hero ──────────────────────────────────────────────────────────────────────
    heroEstimatedRange: ({ low, high }) => `estimated range ₹${low}–₹${high}`,
    // E2 (GG, 2026-09-25): the hero's label line says exactly what the figure is. Tanishq is
    // named only for a real Tanishq reading (app.js heroDisplayState); every estimate says
    // "Our estimate". {when} comes from whenToday/whenYesterday/whenOnDate (IST).
    heroLabelTanishqLive: ({ when }) => `Tanishq's listed 22K rate, checked ${when}`,
    heroLabelTanishqLastChecked: ({ when }) => `Tanishq's listed 22K rate, last checked ${when}`,
    heroLabelEstimateIbja: "Our estimate for today, from India's official gold rate",
    heroLabelEstimateFusion: "Our estimate for today, based on other jewellers' listed rates",
    heroTanishqLastRate: ({ when, price }) => `Tanishq's listed rate, checked ${when}: ₹${price}`,
    // GG 4b (2026-09-25): past 36 h the old figure is still shown, always with date AND time.
    heroTanishqOldRate: ({ when, price }) => `Tanishq's listed rate when last checked, ${when}: ₹${price} — not updated since`,
    whenToday: ({ time }) => `${time} today`,
    whenYesterday: ({ time }) => `${time} yesterday`,
    whenOnDate: ({ time, date }) => `${time}, ${date}`,
    sparklineRange: ({ min, max }) => `₹${min} – ₹${max}`,
    sparklineRangeEstimate: ({ min, max }) => `₹${min} – ₹${max} (estimate)`,
    sparklineAria: ({ dir, delta }) => `7-day price trend: ${dir} ₹${delta}`,
    trendDirUp: "up",
    trendDirDown: "down",

    // ── History ───────────────────────────────────────────────────────────────────
    historySince: ({ date }) => `Since ${date}`,
    historyRange: ({ from, to }) => `${from} – ${to}`,
    historyRangeCard: ({ from, to }) => `${from}–${to}`,
    historyNoReadings: "No readings yet.",
    historyShowMore: ({ n }) => `Show ${n} more`,
    historyShowLess: "Show less",

    // ── Chart labels (Chart.js legend/tooltip) ─────────────────────────────────
    chart22kLabel: ({ k = 22 } = {}) => `${k}K (₹/g)`,
    chart22kTooltip: ({ value, k = 22 }) => `${k}K: ₹${value}`,
    // GG 4c (2026-09-25): the trend chart plots our IBJA-based estimate, never a retailer's rate.
    chartEstimateLabel: ({ k = 22 } = {}) => `${k}K estimate (₹/g)`,
    chartEstimateTooltip: ({ value, k = 22 }) => `${k}K estimate: ≈ ₹${value}`,
    chartNoteEstimate: "Estimate from India's official daily gold rate",
    // Long-term view (flag long_history, OFF). The counts in the note come from the data file.
    longHistoryLabel: "Monthly sample",
    longHistoryTooltip: ({ value, n, min, max, k = 22 }) => n === 1
      ? `${k}K estimate: ≈ ₹${value} (the only official-rate day we have this month)`
      : `${k}K estimate: ≈ ₹${value}, the middle of ${n} official-rate days (₹${min} – ₹${max})`,
    longHistoryNote: ({ without, total }) => `Before June 2026 we only have scattered official-rate days, not daily ones, so these are approximate monthly samples. Each dot is the middle value of the days we have in that month (tap or hover to see how many). ${without} of the ${total} months have no data and so no dot. Dots are not joined. From June 2026 the line is daily.`,
    chartNoteTanishq: "Tanishq's listed rate",
    chartWhatHappened: "Actual price",
    chartFlatHoldEstimate: "Our estimate",
    chartErrInRange: "Official rate inside the range",
    chartErrOutRange: "Official rate outside the range",
    chartErrTooHigh: ({ value }) => `₹${value} too high`,
    chartErrTooLow: ({ value }) => `₹${value} too low`,
    chartErrExact: () => "Exactly right",
    chartTooltipLabeled: ({ label, value }) => `${label}: ₹${value}`,

    // ── Driver context ────────────────────────────────────────────────────────────
    // Weekly headline = lead + two parts. Each part is worded by ITS OWN sign: a part can push
    // against the week's total (e.g. gold down overall while a weaker rupee added some back).
    driverHeadline: ({ lead, first, second }) => `${lead} — ${first}, and ${second}.`,
    driverWeekUp: ({ total }) => `Gold is up about ₹${total} this week`,
    driverWeekDown: ({ total }) => `Gold is down about ₹${total} this week`,
    driverPartGoldAdded: ({ gold }) => `global gold prices added about ₹${gold}`,
    driverPartGoldTookOff: ({ gold }) => `global gold prices took off about ₹${gold}`,
    driverPartGoldFlat: "global gold prices were roughly flat",
    driverPartRupeeAdded: ({ inr }) => `a weaker rupee added about ₹${inr}`,
    driverPartRupeeTookOff: ({ inr }) => `a stronger rupee took off about ₹${inr}`,
    driverPartRupeeFlat: "the rupee was roughly flat",
    driverUpMixed: ({ total }) => `Gold is up about ₹${total} this week, from a mix of global prices and the rupee.`,
    driverDownMixed: ({ total }) => `Gold is down about ₹${total} this week, from a mix of global prices and the rupee.`,
    driverRupeeWeakened: ({ pct, mechanism }) => `The rupee has weakened about ${pct}% over the last 30 days —${mechanism}`,
    driverRupeeStrengthened: ({ pct, mechanism }) => `The rupee has strengthened about ${pct}% over the last 30 days —${mechanism}`,
    driverMechanismWeaker: " a weaker rupee makes imported gold pricier in India.",
    driverMechanismStronger: " a stronger rupee makes imported gold cheaper in India.",
    driverGoldUp: ({ pct }) => `Global gold prices (in dollars) are up about ${pct}% over the last 30 days.`,
    driverGoldDown: ({ pct }) => `Global gold prices (in dollars) are down about ${pct}% over the last 30 days.`,
    driverPremiumDominated: "Indian gold has moved more than the global price or rupee explain — likely import costs or festival demand at home.",
    driverAllFlat: "Nothing much moved over the last 30 days — global prices, the rupee, and local demand have all been quiet.",
    driverStateUnavailable: "Global prices and the rupee have been quiet over the last 30 days — local demand data isn't available to check separately.",

    // ── Accuracy summary (methodology accordion) ────────────────────────────────
    // U2 (2026-09-23): the full technical methodology (verdict rule, next-day
    // range with its p-value, direction-signal detail, drift stats) moved to
    // how-we-know.html/how-we-know-strings.js -- see that file's own header
    // comment. This accordion now shows a short plain summary plus a link.
    // reliabilityDriftOnTrack/Watch/Retrain (already plain, defined above under
    // "Reliability") are reused here rather than duplicated.
    accSummaryIntro: "We regularly compare our estimate with real shop prices and correct it when it drifts.",
    accSummaryDirectionOff: "We don't guess whether prices will rise or fall next.",
    // 2026-11-02: while the approved next-rate direction is off (i18n.js directionSignalState):
    // the normal off-hours hold, or off for another reason.
    accSummaryDirectionHold: "We say whether the next official rate is more likely to be higher or lower only after the US market closes, until India's next morning rate is set.",
    accSummaryDirectionPaused: "We are not saying right now whether prices are more likely to rise or fall.",
    accSummaryLinkText: "See the numbers behind this →",
    accTitle: "How accurate is it?",
    accLead: "What each forecast has done since it went live, against India's official (IBJA) rate for 22K gold, per gram.",
    accEvening: "Late evening, for the next afternoon's rate:",
    accMorning: "After the morning rate, for the same afternoon's rate:",
    accAfternoon: "After the afternoon rate, for the next morning's rate:",
    accRow: ({ days, miss, same, held, of }) => `over ${days} days it missed by ₹${miss} on average. Expecting no change missed by ₹${same}. The rate landed inside our range on ${held} of ${of} days.`,

    // ── Error / degrade paths ────────────────────────────────────────────────────
    errPriceUnavailable: "Price unavailable",
    errCouldntLoadPrice: "Couldn't load the latest price. Check your connection and try again.",
    errCouldntLoadHistory: "Couldn't load price history.",
    // U1 audit (2026-09-23): was "Couldn't load model details" -- "model" is a
    // banned term. This is the error state for the plain accuracy-summary panel
    // (app.js's renderAccuracySummary), not a methodology dump anymore.
    errCouldntLoadMethodology: "This part didn't load — usually because the internet connection dropped. Today's gold price above is not affected. Please refresh the page to try again.",

    // ── Relative time (fmtRelative) ──────────────────────────────────────────────
    relJustNow: "just now",
    relMinAgo: ({ n }) => `${n} min ago`,
    relHoursAgo: ({ n }) => `${n}h ago`,
    relDaysAgo: ({ n }) => `${n}d ago`,

    // ── Page v2 (item 6, flagged OFF) — five-jobs view ───────────────────────────
    // Draft Hindi translations now exist below (hi block, same key names) -- machine-drafted,
    // plain and conversational, listed in the PR body under "New strings for native Hindi
    // review" pending a native speaker's pass before page_v2 ever ships live. t()'s English
    // fallback (see its own comment) still applies to any key a review finds needs reverting.
    pv2AriaLabel: "A five-question view of today's gold price",
    pv2Job1Heading: "1. What's the price now?",
    pv2SourceEstimate: "An estimate, matched to India's official gold rate and Tanishq's own numbers.",
    pv2SourceConsensus: "An estimate from other jewellers' rates — Tanishq and the official rate were both unavailable just now.",
    pv2SourceConfirmed: "Confirmed live at Tanishq.",
    pv2PriceUnavailable: "We don't have a price to show right now.",
    pv2Job2Heading: "2. How sure are we?",
    pv2ConfidenceNote: ({ frac }) => `We show a range, not just one number, because gold prices move day to day. In a test on past days, that range held the real price ${frac}.`,
    pv2ConfidenceUnknown: "We don't have a recent enough track record to say how often our range holds — check back soon.",
    pv2Job3Heading: "3. How much could it move?",
    pv2RangeOneDay: ({ low, high }) => `By the next trading day: likely between ₹${low} and ₹${high}.`,
    pv2RangeSevenDay: ({ low, high }) => `Over the next 7 days: likely between ₹${low} and ₹${high}.`,
    pv2RangeOddsClause: ({ frac }) => ` A range like this has held ${frac} in the past.`,
    pv2RangeUnavailable: "We don't have a short-term range to show today.",
    pv2Job4Heading: "4. Is it a good price?",
    pv2Weekly30dLabel: "Compared with the last month:",
    pv2Weekly90dLabel: "Compared with the last three months:",
    pv2WeeklyLower: ({ count, n }) => `Lower than on ${count} of the last ${n} weeks.`,
    pv2WeeklyHigher: ({ count, n }) => `Higher than on ${count} of the last ${n} weeks.`,
    pv2WeeklyAboutSame: ({ n }) => `About the same as most of the last ${n} weeks.`,
    pv2WeeklyTooLittleData: "We don't have enough weeks of price history yet to say.",
    pv2Job5Heading: "5. What will I pay?",
    // F1 (markup_meter): Tanishq-vs-market only, per the brief -- no store-to-store
    // comparison (terms decision pending GG, see PR body).
    pv2MarkupHeading: "How Tanishq compares to the market",
    pv2MarkupLine: ({ pct, suffix }) => `Tanishq is charging about ${pct}% above the market rate today${suffix}`,
    pv2MarkupSuffixHigher: " — higher than usual.",
    pv2MarkupSuffixLower: " — lower than usual.",
    pv2MarkupSuffixUsual: " — about usual.",
    // F2 (wait_or_buy): heading only -- the sentence body comes verbatim from
    // data/wait_or_buy_today.json (see app.js's pv2ExtractSentences), never built here.
    pv2WaitOrBuyHeading: "Should I wait or buy now?",
    // F4 (event_watch): heading only -- same verbatim-sentence contract as F2 above.
    pv2EventWatchHeading: "Upcoming events that could move the price",

    // ── Narrowing-range card (flag narrowing_range, OFF; docs/design/NARROWING_RANGE_CARD.md) ──
    // Times arrive pre-formatted in the visitor's own zone (app.js narrowingTimeLabel). No wording
    // here may claim accuracy or promise a result: it is an estimated range, an estimate, not a promise.
    nrTitle: "Where the next official rate may land",
    nrUpdated: ({ at }) => `Estimate issued ${at}`,
    nrLead: ({ fix }) => `Estimated range for India's official 22K rate at ${fix}, per gram (not the shop price at the top).`,
    nrRowsAria: "Estimated range at each update time",
    nrRowHours: ({ h }) => `${h} h before the official rate`,
    nrLatest: "Latest",
    nrNote: "Closer to the official update there is less time for the price to move, so the range tends to be narrower. It is an estimate, not a promise.",
    nrLiveRecord: ({ n, k }) => `In the last ${n} live days the official rate landed inside the latest estimate's range ${k} times.`,
    nrLoading: "Loading the latest estimate…",
    nrError: "We could not load the estimate just now. The price above is unaffected.",
    nrRetry: "Try again",
    nrEmpty: "No estimate for the next official rate yet.",
    nrEmptyNext: ({ at }) => `The next estimate is due around ${at}.`,
    nrEmptyNeutral: "It will appear here when the next estimate is ready.",
  },

  hi: {
    // Hindi wording follows docs/HINDI_GLOSSARY.md (one concept, one wording). Rewritten 2026-10 for
    // natural spoken Hindi; LLM-consensus checked, NOT native-reviewed (reports/hindi_audit_2026-10/).
    // ── Static shell (index.html) ──────────────────────────────────────────────
    pageTitle: "आज सोने का भाव · क्या यह सही भाव है?",
    pageDescription: "22 कैरेट सोने का भाव — असली दुकान के भाव के क़रीब, और जब मिल सके तब Tanishq के बताए भाव से मिलाकर। देखें कि आज का भाव पिछले कुछ हफ़्तों के मुक़ाबले ऊपर है या नीचे।",
    accSummaryIntro: "हम अपने अनुमान को नियमित रूप से दुकान के असली भाव से मिलाते हैं, और भाव से दूर जाने पर उसे ठीक करते हैं।",
    accSummaryDirectionOff: "हम यह अंदाज़ा नहीं लगाते कि भाव आगे बढ़ेगा या घटेगा।",
    // 2026-11-03, LLM consensus (docs/HINDI_CONTESTED.md)
    accSummaryDirectionHold: "अगले आधिकारिक भाव के बढ़ने की संभावना ज़्यादा है या घटने की, यह हम सिर्फ़ अमेरिकी बाज़ार बंद होने के बाद से भारत का अगला सुबह का भाव तय होने तक बताते हैं।",
    accSummaryDirectionPaused: "अभी हम यह नहीं बता रहे कि भाव बढ़ने की संभावना ज़्यादा है या घटने की।",
    accSummaryLinkText: "इनके पीछे के आंकड़े देखें →",
    accTitle: "यह अनुमान कितना सही निकलता है?",
    accLead: "शुरू होने के बाद से हर अनुमान कितना सही रहा, भारत के आधिकारिक (IBJA) 22 कैरेट सोने के भाव से मिलाकर, प्रति ग्राम।",
    accEvening: "देर शाम का अनुमान, अगली दोपहर के भाव के लिए:",
    accMorning: "सुबह के भाव के बाद का अनुमान, उसी दोपहर के भाव के लिए:",
    accAfternoon: "दोपहर के भाव के बाद का अनुमान, अगली सुबह के भाव के लिए:",
    accRow: ({ days, miss, same, held, of }) => `${days} दिनों में अनुमान और असली भाव में औसतन ₹${miss} का फ़र्क़ रहा। अगर मान लेते कि भाव नहीं बदलेगा, तो फ़र्क़ ₹${same} रहता। ${of} में से ${held} दिन भाव हमारी बताई सीमा के अंदर रहा।`,
    karatToggleAriaLabel: "सोने की शुद्धता",
    perGram: "प्रति ग्राम",
    appTitle: "Gold Tracker",
    refreshLabel: "डेटा रीफ़्रेश करें",
    pwaHelpBtnLabel: "iPhone पर ऑटो-रीफ़्रेश के बारे में",
    pwaHelpBtnTitle: "ऑटो-रीफ़्रेश के बारे में",
    pwaHelpPanelText: 'iOS बैकग्राउंड में होम-स्क्रीन ऐप्स को कम बार अपडेट करता है। ताज़ा भाव के लिए <strong>↻</strong> दबाएं। अगर भाव अटका रहे, तो ऐप स्विचर खोलें (ऊपर स्वाइप करके रोके रखें), इस ऐप को स्वाइप करके हटा दें और होम स्क्रीन से दोबारा खोलें — इससे पूरा रीलोड हो जाएगा।',
    dismissLabel: "बंद करें",
    installPromptText: 'जल्दी खोलने के लिए इसे होम स्क्रीन पर जोड़ लें: <strong>Share</strong> दबाएं, फिर <strong>Add to Home Screen</strong>।',
    firstVisitText: (params) => params
      ? `दुकानों में 22 कैरेट सोने का भाव: Tanishq का बताया भाव आमतौर पर हर ${params.hours} घंटे में पढ़ा जाता है (पिछले ${params.days} दिनों में सबसे लंबा इंतज़ार, चल रहा इंतज़ार भी गिनकर: ${params.longestHours} घंटे; ${params.asOf} को निकाला गया) और जब हो सके तब हमारे भाव को उससे मिलाया जाता है। भाव अनुमानित हो तो हम साफ़ बता देते हैं।`
      : "दुकानों में 22 कैरेट सोने का भाव, तय समय पर जांचा जाता है और जब हो सके तब Tanishq के बताए भाव से मिलाया जाता है। भाव अनुमानित हो तो हम साफ़ बता देते हैं।",
    shareLabel: "शेयर करें",
    shareTextWithPrice: ({ price }) => `आज 22 कैरेट सोने का भाव ₹${price}/ग्राम है — Gold Tracker पर देखें`,
    shareTextGeneric: "Gold Tracker पर आज का सोने का भाव देखें",
    shareCopied: "लिंक कॉपी हो गया!",
    shareCopyLink: "लिंक कॉपी करें",
    shareCopyFailed: "लिंक कॉपी नहीं हो सका",
    heroAriaLabel: "22 कैरेट सोने का आज का भाव और ख़रीदने का सुझाव",
    eyebrow: "22 कैरेट सोना · प्रति ग्राम",
    // LLM consensus, not native review (reports/hindi_since/)
    sinceYesterday: "बीते कल से",
    sinceDate: ({ date }) => `${date} से`,
    sparklineLabelLeft: "7 दिन",
    comparisonAriaLabel: "आज का भाव हाल के औसत से कैसा है",
    cmpHeading7d: "7 दिन के औसत से",
    cmpHeading30d: "30 दिन के औसत से",
    cmpHeadingFloor: "30 दिन का सबसे कम",
    karatAriaLabel: "24 कैरेट और 18 कैरेट सोने का भाव",
    karatLabel24: "24 कैरेट",
    karatLabel18: "18 कैरेट",
    karatSub24: "प्रति ग्राम · 99.9% शुद्ध",
    karatSub18: "प्रति ग्राम · 75% शुद्ध",

    // ── Purchase calculator ─────────────────────────────────────────────────────
    calcAriaLabel: "ख़रीद का ख़र्च निकालने वाला कैलकुलेटर",
    calcHeading: "आपको कितना पड़ेगा?",
    calcGramsLabel: "ग्राम",
    calcGramsAriaLabel: "ग्राम में मात्रा",
    calcPresetsLegend: "गहने का प्रकार",
    calcPresetCoins: "सिक्के और सादी चेन",
    calcPresetCoinsRange: "सोने की कीमत का 3–8%, आम तौर पर 5%",
    calcPresetPlain: "सादी चूड़ियां और अंगूठियां",
    calcPresetPlainRange: "सोने की कीमत का 8–12%, आम तौर पर 10%",
    calcPresetIntricate: "बारीक काम या एंटीक डिज़ाइन",
    calcPresetIntricateRange: "सोने की कीमत का 15–25%, आम तौर पर 20%",
    calcPresetCustom: "अपना",
    calcPresetCustomHint: "अपने ज्वेलर का मेकिंग चार्ज पता है? नीचे डालें।",
    calcMakingModePct: "सोने की कीमत का %",
    calcMakingModePerGram: "₹ प्रति ग्राम",
    calcCustomValueLabel: "मेकिंग चार्ज",
    calcCustomInvalid: "मेकिंग चार्ज 0 या उससे ज़्यादा डालें।",
    calcKaratLabel22: "22 कैरेट",
    calcRowGoldValue: "सोने की कीमत",
    calcRowMaking: "मेकिंग चार्ज",
    calcRowMakingWithPct: ({ pct }) => `मेकिंग चार्ज (${pct}%)`,
    calcRowGst: ({ pct }) => `GST (${pct}%)`,
    calcRowTotal: "कुल",
    calcRangeLabel: ({ range }) => `रेंज ${range}`,
    calcOtherKaratsRange: ({ k24, k18 }) => `24 कैरेट: ${k24} · 18 कैरेट: ${k18}`,
    calcRateUsedIbja: ({ rate }) => `इस्तेमाल हुआ भाव: 22 कैरेट ₹${rate}/ग्राम — हमारा अनुमान`,
    calcRateUsedFusion: ({ rate }) => `इस्तेमाल हुआ भाव: 22 कैरेट ₹${rate}/ग्राम — दुकानों के औसत भाव का अनुमान`,
    calcRateUsedTanishq: ({ rate, date }) => `इस्तेमाल हुआ भाव: 22 कैरेट ₹${rate}/ग्राम — ${date} को Tanishq का बताया भाव`,
    calcEstimatedNote: "आज का भाव अनुमानित है, इसलिए यह कुल भी अनुमानित है।",
    calcStaleNote: ({ rel }) => `यह आख़िरी पक्के भाव से निकाला गया है, जो ${rel} का है।`,
    calcEstimateStoresVary: "अनुमान — हर दुकान पर थोड़ा फ़र्क़ होता है।",
    calcDisclaimer: "आपके ज्वेलर का बिल अलग होगा — हॉलमार्किंग (HUID) शुल्क, नग, वेस्टेज और दुकान का अपना भाव इसमें शामिल नहीं हैं।",
    calcEmptyState: "ख़र्च देखने के लिए ग्राम में मात्रा डालें।",

    // ── Bill checker ─ checked blind by several local models (LLM consensus, not native review),
    // reports/hindi_bill_checker/. ───────────────────────────────────────────────
    billHeading: "ज्वेलर का बिल जांचें",
    billIntro: "अपने बिल के नंबर यहां लिखें। हम हिसाब दोबारा लगाते हैं और बिल के सोने के भाव को अपने भाव से मिलाते हैं। आप जो लिखते हैं, वह आपके फ़ोन या कंप्यूटर से बाहर नहीं जाता।",
    billKaratLabel: "शुद्धता",
    billKaratOption: ({ karat }) => `${karat} कैरेट`,
    billGramsLabel: "सोने का वज़न (ग्राम)",
    billRateLabel: "बिल पर सोने का भाव (₹ प्रति ग्राम)",
    billMakingUnitLabel: "मेकिंग चार्ज का हिसाब",
    billMakingUnitTotal: "कुल ₹ में",
    billStonesLabel: "गहने में जड़े नग (₹)",
    billOtherLabel: "हॉलमार्किंग और दूसरे चार्ज (₹)",
    billOtherGstLabel: "इन दूसरे चार्ज पर GST",
    billOtherGstWith: "3%, बाकी बिल के साथ",
    billOtherGstOwn: "लिखी रकम में GST शामिल है",
    billStonesRow: "नग",
    billOtherRow: "हॉलमार्किंग और दूसरे चार्ज",
    billOtherRowOwnGst: "हॉलमार्किंग और दूसरे चार्ज, GST के साथ",
    billTotalLabel: "बिल का कुल (₹)",
    billEmpty: "बिल से वज़न, सोने का भाव, मेकिंग चार्ज और कुल रकम डालें।",
    billInvalid: "निशान लगा नंबर देखें: वज़न, भाव और कुल 0 से ज़्यादा होने चाहिए, और चार्ज 0 या उससे ज़्यादा।",
    billRecomputed: "हमारे हिसाब से कुल",
    billAddsUp: ({ tol }) => `बिल का हिसाब सही बैठता है (₹${tol} तक के फ़र्क़ के अंदर)।`,
    billHigher: ({ gap }) => `बिल अपने ही नंबरों के जोड़ से ₹${gap} ज़्यादा है। हो सकता है इसमें कोई ऐसा चार्ज हो जो आपने यहां नहीं लिखा।`,
    billMakingAt5: "यह फ़र्क़ मेकिंग चार्ज पर 3% की जगह 5% GST लगाने के बराबर है। टैक्स विभाग का जवाब है कि गहने की पूरी कीमत पर 3% GST लगता है, चाहे मेकिंग चार्ज अलग से दिखाया गया हो।",
    billLower: ({ gap }) => `बिल अपने ही नंबरों के जोड़ से ₹${gap} कम है। हो सकता है कोई छूट दी गई हो।`,
    billRefEstimate: "आज के हमारे अनुमान",
    billRefTanishq: ({ date }) => `${date} को Tanishq के बताए भाव`,
    billRateSame: ({ karat, rate, source }) => `सोने का भाव: ${karat} कैरेट के लिए ${source} (₹${rate} प्रति ग्राम) के बराबर।`,
    billRateHigher: ({ karat, rate, diff, pct, source }) => `सोने का भाव: ${karat} कैरेट के लिए ${source} (₹${rate} प्रति ग्राम) से ₹${diff} प्रति ग्राम (${pct}%) ज़्यादा।`,
    billRateLower: ({ karat, rate, diff, pct, source }) => `सोने का भाव: ${karat} कैरेट के लिए ${source} (₹${rate} प्रति ग्राम) से ₹${diff} प्रति ग्राम (${pct}%) कम।`,
    billRateUnknown: ({ karat }) => `मिलाने के लिए हमारे पास अभी ${karat} कैरेट का भाव नहीं है।`,
    billMakingNote: ({ pct }) => `मेकिंग चार्ज: सोने की कीमत का ${pct}%। गहने के प्रकार के हिसाब से आम रेंज सोने के भाव वाले पेज पर "आपको कितना पड़ेगा?" में दी है।`,
    toolsPageTitle: "सोने का बिल और पुराने सोने की कीमत जांचें",
    toolsPageDescription: "सोने के गहने ख़रीदने के लिए दो मुफ़्त कैलकुलेटर: ज्वेलर के बिल का हिसाब 3% GST के साथ दोबारा लगाएं, और देखें कि बदलने पर पुराने सोने की कीमत कितनी होगी। आप जो लिखते हैं, वह आपके फ़ोन या कंप्यूटर से बाहर नहीं जाता।",
    toolsHeading: "बिल या पुराने सोने की कीमत जांचें",
    toolsBack: "आज सोने का भाव",
    toolLinksAriaLabel: "ख़रीदारी के लिए और कैलकुलेटर",
    billDisclaimer: "हर दुकान अपना भाव ख़ुद तय करती है और भाव दिन में भी बदलता है, इसलिए बिल वाले दिन के भाव से मिलाएं।",
    billGstNote: () => `तैयार गहने की पूरी कीमत पर 3% GST लगता है, चाहे मेकिंग चार्ज अलग से दिखाया गया हो (<a href="https://www.gstcouncil.gov.in/sites/default/files/2024-02/sectoral-fq-gems-jewellery.pdf" target="_blank" rel="noopener">टैक्स विभाग के सवाल-जवाब, सवाल 7</a>)। हॉलमार्किंग हर बिल में एक जैसी नहीं दिखाई जाती, इसलिए चुनें कि आपके बिल में कैसे है।`,
    billScope: "यह ख़रीदे गए तैयार गहनों के बिल के लिए है। अलग से ख़रीदे गए नग, या अपना सोना देकर बनवाए गहनों का मेकिंग चार्ज इसमें शामिल नहीं है। अगर बिल में से पुराने सोने की कीमत घटाई गई है, तो घटाने से पहले का कुल लिखें।",

    // ── Old-gold exchange ─ checked blind by several local models (LLM consensus, not native review),
    // reports/hindi_old_gold/. ───────────────────────────────────────────────
    oldGoldHeading: "बदलने पर पुराने सोने की कीमत कितनी होगी?",
    oldGoldIntro: "अपने पुराने सोने का वज़न और शुद्धता लिखें। हम उसकी कीमत निकालते हैं, और नया गहना जोड़ने पर यह भी कि कितना देना बाकी रहेगा। आप जो लिखते हैं, वह आपके फ़ोन या कंप्यूटर से बाहर नहीं जाता।",
    oldGoldKaratLabel: "दुकान की जांच में निकली शुद्धता",
    oldGoldGramsLabel: "नग के बिना सोने का वज़न (ग्राम)",
    oldGoldRateLabel: "पुराने सोने का दुकान का भाव (₹ प्रति ग्राम), अगर पता हो",
    oldGoldCutLabel: "दुकान की कटौती (%)",
    oldGoldCutHint: "आपकी दुकान जितना काटती है, वह लिखें। कुछ न काटे तो 0 लिखें।",
    oldGoldNewLabel: "नए गहने की कीमत, एक्सचेंज और GST से पहले (₹), ज़रूरी नहीं",
    oldGoldEmpty: "पुराने सोने का वज़न डालें।",
    oldGoldNoRate: ({ karat }) => `हमारे पास अभी ${karat} कैरेट का भाव नहीं है। दुकान का भाव डालें।`,
    oldGoldInvalid: "निशान लगा नंबर देखें: वज़न और भाव 0 से ज़्यादा, कटौती 0 से 100 के बीच, और कीमत 0 या उससे ज़्यादा होनी चाहिए।",
    oldGoldFull: "कटौती से पहले का दाम",
    oldGoldNeedCut: "कटौती के बाद का दाम देखने के लिए दुकान की कटौती लिखें।",
    oldGoldCutRow: ({ pct }) => `कटौती (${pct}%)`,
    oldGoldWorth: "आपके पुराने सोने का दाम",
    oldGoldNewRow: "नया गहना",
    oldGoldGstRow: ({ pct }) => `नए गहने पर GST (${pct}%)`,
    oldGoldPay: "देना बाकी",
    oldGoldLeftOver: "पुराने सोने की बची हुई कीमत",
    oldGoldOwnRate: ({ rate }) => `यह हिसाब आपके लिखे भाव (₹${rate} प्रति ग्राम) से लगाया गया है।`,
    oldGoldPageRate: ({ karat, rate, source }) => `यह हिसाब ${karat} कैरेट के लिए ${source} (₹${rate} प्रति ग्राम) से लगाया गया है। पुराने सोने के लिए दुकान का भाव अलग हो सकता है।`,
    oldGoldExamples: () => `छपे हुए दो उदाहरण, कोई आम दर नहीं: अक्टूबर 2025 में Tanishq ने <a href="https://www.tata.com/newsroom/business/tanishq-festive-season-gold" target="_blank" rel="noopener">सीमित समय के लिए 0%</a> कटौती का विज्ञापन दिया था, और <a href="https://newsable.asianetnews.com/gallery/business/how-to-avoid-hidden-charges-when-exchanging-old-gold-jewelry-g3ciiex" target="_blank" rel="noopener">22 अप्रैल 2026 की एक ख़बर</a> में लिखा था कि ज्वेलर वज़न का 2 से 4% काट सकते हैं। आपकी दुकान की कटौती अलग हो सकती है।`,
    oldGoldGstNote: () => `यहां GST नए गहने की पूरी कीमत पर जोड़ा गया है, पुराना सोना घटाने के बाद बची रकम पर नहीं। यह <a href="https://cbic-gst.gov.in/pdf/01062021-CGST-Rules-2017-Part-A-Rules.pdf" target="_blank" rel="noopener">GST के नियम 27</a> में दिए फ़ोन के उदाहरण से हमारी समझ है।`,
    oldGoldScope: "शुद्धता बदलने से कीमत बदलती है, इसलिए वही शुद्धता चुनें जो दुकान की जांच में निकली हो। नग और दुकान की कोई और फ़ीस इसमें शामिल नहीं है।",

    // ── Silver rate (flag silver_rate). LLM consensus, not native review (reports/hindi_silver/).
    silverHeading: "चांदी का भाव",
    silverSource: "चांदी 999 का IBJA का भाव। IBJA ज्वैलर्स का वही संगठन है जिसके सोने के भाव भी हम इस्तेमाल करते हैं। GST शामिल नहीं है।",
    silverPerKg: "प्रति किलो",
    silverSmall: ({ ten, one }) => `₹${ten} प्रति 10 ग्राम · ₹${one} प्रति ग्राम`,
    silverWhenAm: ({ date }) => `${date} का सुबह का भाव`,
    silverWhenPm: ({ date }) => `${date} का दोपहर का भाव`,
    // {since} is sinceYesterday or sinceDate; the three lines are checked in reports/hindi_since/
    silverUp: ({ delta, pct, since }) => `↑ ${since} ₹${delta} प्रति किलो (${pct}%) ज़्यादा`,
    silverDown: ({ delta, pct, since }) => `↓ ${since} ₹${delta} प्रति किलो (${pct}%) कम`,
    silverSame: ({ since }) => `${since} कोई बदलाव नहीं`,
    silverLatest: "हमारे पास यही सबसे नया भाव है। शनिवार, रविवार और छुट्टियों पर IBJA भाव जारी नहीं करता।",
    silverOld: ({ days }) => `यह भाव ${days} दिन पुराना है, इसलिए हो सकता है कि अब सही न हो।`,
    silverScope: "दुकान की कीमत अलग हो सकती है: GST और मेकिंग चार्ज अलग से जुड़ते हैं। हम चांदी के अगले भाव का अनुमान अभी परख रहे हैं। आने वाले दिनों में अगर वह \"भाव नहीं बदलेगा\" मानने से बेहतर रहा, तभी हम उसे दिखाएंगे।",
    silverError: "अभी चांदी का भाव नहीं दिखा पा रहे हैं।",
    silverPageTitle: "आज का चांदी का भाव, प्रति किलो और प्रति ग्राम",
    silverPageDescription: "IBJA का आज का चांदी 999 का भाव: 1 किलो, 10 ग्राम और 1 ग्राम के लिए। साथ में पिछले दिन से बदलाव, भाव का चार्ट और ख़र्च का कैलकुलेटर।",
    metalSwitchLabel: "सोना या चांदी",
    metalGold: "सोना",
    metalSilver: "चांदी",
    silverToday: "आज का भाव",
    silverChartLabel: "चांदी के भाव का चार्ट",
    silverChartNote: "IBJA का दोपहर का भाव, ₹ प्रति किलो, GST के बिना।",
    silverChartFrom: ({ date }) => `हमारे पास ${date} से भाव हैं।`,
    silverChartError: "अभी चार्ट नहीं दिखा पा रहे हैं।",
    silverShopHeading: "दुकान का भाव",
    silverShopPerG: "प्रति ग्राम",
    silverShopSmall: ({ ten, kg }) => `₹${ten} प्रति 10 ग्राम · ₹${kg} प्रति किलो`,
    silverShopSource: ({ date }) => `${date} को Malabar Gold & Diamonds की साइट पर दिया 999 चांदी का भाव। दूसरी दुकानों का भाव अलग हो सकता है।`,
    silverShopGst: "साइट पर यह नहीं लिखा है कि इस भाव में GST शामिल है या नहीं।",
    silverShopToday: "आज का भाव।",
    silverShopLatest: "यह सबसे नया भाव है जो हमने पढ़ा है।",
    silverRefHeading: "आधिकारिक भाव",
    silverCmpBelow: "औसत से कम",
    silverCmpAbove: "औसत से ज़्यादा",
    silverCmpAt: "औसत के बराबर",
    silverCmpLow: ({ date }) => `${date} के भाव से ज़्यादा`,
    silverCmpAtLow: "इन 30 दिनों का सबसे कम भाव",
    silverCmpNote: ({ date }) => `${date} के दोपहर के भाव (₹ प्रति किलो) की पिछले 7 और 30 दिनों से तुलना।`,
    silverWeekUp: ({ delta, pct, from, to, d1, d2 }) => `पिछले एक हफ़्ते में चांदी का भाव ₹${delta} प्रति किलो (${pct}%) बढ़ा: ${d1} को ₹${from} था, ${d2} को ₹${to}।`,
    silverWeekDown: ({ delta, pct, from, to, d1, d2 }) => `पिछले एक हफ़्ते में चांदी का भाव ₹${delta} प्रति किलो (${pct}%) घटा: ${d1} को ₹${from} था, ${d2} को ₹${to}।`,
    silverWeekSame: ({ to, d1, d2 }) => `चांदी का भाव एक हफ़्ते पहले जितना ही है: ${d1} और ${d2} को ₹${to} प्रति किलो।`,
    silverMovUsdUp: ({ d1, d2, pct }) => `${d1} से ${d2} के बीच दुनिया के बाज़ार में चांदी का भाव (डॉलर में) ${pct}% बढ़ा।`,
    silverMovUsdDown: ({ d1, d2, pct }) => `${d1} से ${d2} के बीच दुनिया के बाज़ार में चांदी का भाव (डॉलर में) ${pct}% घटा।`,
    silverMovUsdSame: ({ d1, d2 }) => `${d1} से ${d2} के बीच दुनिया के बाज़ार में चांदी का भाव (डॉलर में) नहीं बदला।`,
    silverMovInrWeak: ({ pct }) => `डॉलर के मुकाबले रुपया ${pct}% कमज़ोर हुआ। इससे भारत में भाव बढ़ता है।`,
    silverMovInrStrong: ({ pct }) => `डॉलर के मुकाबले रुपया ${pct}% मज़बूत हुआ। इससे भारत में भाव घटता है।`,
    silverMovInrSame: "डॉलर के मुकाबले रुपया नहीं बदला।",
    silverMovIbja: ({ change }) => `इसी दौरान IBJA के चांदी के भाव में ${change} का बदलाव हुआ।`,
    silverMovNote: "दुनिया के बाज़ार का भाव: न्यूयॉर्क के COMEX बाज़ार में चांदी का वायदा भाव, IBJA के दोपहर के भाव के समय पर।",
    silverPurity999: "999 (99.9% शुद्ध)",
    silverPurity925: "925 (92.5% शुद्ध)",
    silverMakingPct: "चांदी की कीमत का %",
    silverMakingInvalid: ({ max }) => `मेकिंग चार्ज 0 से ${max} के बीच डालें।`,
    silverCalcMetal: ({ grams, purity }) => `चांदी ${purity}, ${grams} ग्राम`,
    silverCalcNote: "IBJA के भाव पर। चांदी और मेकिंग चार्ज, दोनों को मिलाकर 3% GST लगता है। दुकान अपना मुनाफ़ा अलग से जोड़ सकती है। मेकिंग चार्ज न हो तो वह जगह खाली छोड़ दें।",
    silverFactsHeading: "इस भाव के बारे में",
    silverFact999: "999 चांदी यानी 99.9% शुद्ध चांदी। यह धातु का भाव है, दुकान में मिलने वाले सिक्के या गहने की कीमत नहीं।",
    silverFact925: "चांदी के कई गहने 925 के होते हैं, यानी 92.5% शुद्ध। इसलिए उनके हर ग्राम में चांदी कम होती है।",
    silverFactDays: "IBJA सोमवार से शुक्रवार, छुट्टियों को छोड़कर, सुबह और दोपहर का भाव जारी करता है। चार्ट, तालिका और तुलना में दोपहर का भाव है। जिस दिन भाव नहीं आता, उस दिन के लिए हम अपनी ओर से कुछ नहीं भरते।",
    silverFactCheck: "हम IBJA का पेज दिन में कई बार पढ़ते हैं। भाव में एक बार में 15% से ज़्यादा का बदलाव हो, तो बाद के किसी दिन का भाव उसकी पुष्टि करे, तभी हम उसे दिखाते हैं।",

    commentaryAriaLabel: "बाज़ार का हाल",
    todaysReadEyebrow: "आज का हाल",
    modelSignalAriaLabel: "आज का भाव हाल के भाव से कैसा है",
    goodPriceHeading: "आज का भाव हाल के भाव से कैसा है",
    driverAriaLabel: "सोने का भाव किस वजह से बदल रहा है",
    driverHeading: "भाव किस वजह से बदल रहा है?",
    chartAriaLabel: "भाव का ट्रेंड चार्ट",
    priceTrendHeading: "भाव का ट्रेंड",
    rangeToggleAriaLabel: "चार्ट की अवधि",
    rangeAll: "सारे",
    sectionKaratNote: "22 कैरेट · प्रति ग्राम",
    chartCanvasAriaLabel: "सोने के भाव का ट्रेंड चार्ट",
    historyAriaLabel: "पुराने भाव",
    historyHeading: "पुराने भाव",
    thWhen: "कब",
    thDelta: "बदलाव",
    loadingText: "लोड हो रहा है…",
    historyCardsAriaLabel: "दर्ज किए गए भाव",
    methodologySummary: "यह कैसे काम करता है",
    footerBody: (params) => `भाव <a href="https://ibjarates.com/" target="_blank" rel="noopener">IBJA</a> (भारत का आधिकारिक रोज़ का सोने का भाव) से लिए जाते हैं और दुकान के भाव से मिलाकर ठीक किए जाते हैं; जब मिल सके तब <a href="https://www.tanishq.co.in/gold-rate.html?lang=en_IN" target="_blank" rel="noopener">Tanishq</a> का बताया भाव भी देखा जाता है।`,
    noScriptNote: "कृपया JavaScript चालू करें: इसके बिना यह पेज भाव नहीं दिखा सकता।",
    footerMuted: "यह निवेश की सलाह नहीं है। भाव मोटे अंदाज़े के लिए हैं।",
    bottomNavAriaLabel: "पेज के हिस्से",
    navHome: "आज",
    navTrend: "ट्रेंड",
    navHistory: "पुराने भाव",
    navInfo: "जानकारी",
    langToggleAriaLabel: "भाषा बदलें",
    themeToLight: "लाइट मोड चालू करें",
    themeToDark: "डार्क मोड चालू करें",

    // ── Verdict (computeVerdict) ────────────────────────────────────────────────
    verdictHeadlineUnknown: "अभी काफ़ी डेटा नहीं है",
    verdictReasonUnknown: "कुछ और भाव दर्ज होने के बाद फिर देखें।",
    verdictHeadlineDown: "इस हफ़्ते सोना सस्ता हो रहा है",
    verdictHeadlineUp: "इस हफ़्ते सोना महंगा हो रहा है",
    verdictHeadlineFlat: "इस हफ़्ते भाव स्थिर है",
    verdictReasonDown: ({ delta, avgDelta }) =>
      avgDelta != null
        ? `इस हफ़्ते भाव ₹${delta} घटा है, और महीने के आम भाव से ₹${avgDelta} कम है।`
        : `इस हफ़्ते भाव ₹${delta} घटा है।`,
    verdictReasonUp: ({ delta, avgDelta }) =>
      avgDelta != null
        ? `इस हफ़्ते भाव ₹${delta} बढ़ा है, और महीने के आम भाव से ₹${avgDelta} ज़्यादा है।`
        : `इस हफ़्ते भाव ₹${delta} बढ़ा है।`,
    verdictReasonFlatBarely: "इस हफ़्ते भाव में मुश्किल से कोई बदलाव हुआ।",
    verdictReasonFlatMoved: ({ dirWord, amount }) =>
      `इस हफ़्ते भाव ${dirWord}, ₹${amount} तक — यह हफ़्ते के आम उतार-चढ़ाव के दायरे में है।`,
    verdictHeadlineFlatDayMove: "हफ़्ता लगभग स्थिर, पर ताज़ा बदलाव बड़ा",
    verdictReasonFlatDayMove: ({ weekText, dayWord, amount, since }) =>
      `हफ़्ते में भाव ज़्यादा नहीं बदला (${weekText}), पर दुकान का भाव ${since} ₹${amount} ${dayWord}।`,
    weekTextBarely: "मुश्किल से बदला",
    weekTextMoved: ({ dirWord, amount }) => `${dirWord}, ₹${amount} तक`,
    dayWordUp: "बढ़ा",
    dayWordDown: "घटा",
    dirWordUp: "थोड़ा ऊपर गया",
    dirWordDown: "थोड़ा नीचे आया",
    dirWordUnchanged: "जस का तस रहा",
    heroFallbackReason: "पहले भाव का इंतज़ार है।",
    noChangeLabel: "कोई बदलाव नहीं",

    // ── Comparison cards ────────────────────────────────────────────────────────
    avgLabel7d: "7 दिन का औसत",
    avgLabel30d: "30 दिन का औसत",
    cmpCheaperThan: ({ avgLabel }) => `${avgLabel} से सस्ता`,
    cmpPricierThan: ({ avgLabel }) => `${avgLabel} से महंगा`,
    cmpAtAvg: "औसत के बराबर",
    cmpNotEnoughData: "काफ़ी डेटा नहीं",
    cmpAtLow: "सबसे कम पर",
    cmpLowestPrice: "इस महीने का सबसे कम भाव",
    cmpAboveLowest: "इस महीने के सबसे कम भाव से ऊपर",
    cmpBasisEstimate: ({ price, date }) => `यह तुलना भारत के आधिकारिक सोने के भाव से बने हमारे रोज़ के अनुमान (${date} को ₹${price}) पर है, ऊपर दिखाए दुकान के भाव पर नहीं।`,
    cmpBasisEstimateOnly: ({ price, date }) => `यह तुलना भारत के आधिकारिक सोने के भाव से बने हमारे रोज़ के अनुमान (${date} को ₹${price}) पर है।`,
    verdictBasisEstimate: "भारत के आधिकारिक सोने के भाव से बने हमारे रोज़ के अनुमान पर मापा गया।",

    // ── Today's read (composeTodaysRead) ───────────────────────────────────────
    readNoSignals: "आज के बारे में कुछ कहने लायक़ पुराना भाव अभी हमारे पास नहीं है — कुछ और भाव दर्ज होने के बाद फिर देखें।",
    readNoTrendCheap: "आज का भाव इस महीने के हिसाब से कम है।",
    readNoTrendHigh: "आज का भाव इस महीने के हिसाब से ज़्यादा है।",
    readNoTrendMid: "आज का भाव इस महीने के आम भाव के आसपास है।",
    readCheapStillFalling: "आज का भाव इस महीने के हिसाब से कम है, और अभी भी गिर रहा है — अभी टिका नहीं है।",
    readCheapSteadying: "आज का भाव इस महीने के हिसाब से कम है, और हाल की गिरावट के बाद अब टिकता दिख रहा है।",
    readHighRising: "आज का भाव इस महीने के हिसाब से ज़्यादा है, और अभी भी चढ़ रहा है।",
    readHighSlowed: "आज का भाव इस महीने के हिसाब से ज़्यादा है, हालांकि चढ़ने की रफ़्तार धीमी हो गई है।",
    readFalling: "पिछले एक महीने में भाव नरम पड़ा है, हालांकि आज का भाव अभी ख़ास सस्ता नहीं है।",
    readRising: "पिछले एक महीने में भाव चढ़ा है, हालांकि आज का भाव अभी ख़ास महंगा नहीं है।",
    readFlat: "इस महीने भाव काफ़ी टिका रहा है — आज का भाव आम भाव के आसपास है।",

    // ── Good-price signals ──────────────────────────────────────────────────────
    verdictLeadCheap: "इस महीने आप आम भाव से कम दे रहे हैं",
    verdictLeadBelowMid: "इस महीने आप आम भाव से थोड़ा कम दे रहे हैं",
    verdictLeadMid: "इस महीने आप लगभग आम भाव ही दे रहे हैं",
    verdictLeadHigh: "इस महीने आप आम भाव से थोड़ा ज़्यादा दे रहे हैं",
    supportLine1Cheap: "इस महीने के ज़्यादातर दिनों से सस्ता।",
    supportLine1BelowMid: "इस महीने के आम भाव से थोड़ा कम।",
    supportLine1Mid: "इस महीने के बीच के भाव के आसपास।",
    supportLine1High: "इस महीने के ज़्यादातर दिनों से महंगा।",
    proofLineCheaper: ({ days, total }) => `पिछले एक महीने के ${total} आधिकारिक भाव वाले दिनों में से ${days} दिनों से सस्ता।`,
    proofLinePricier: ({ days, total }) => `पिछले एक महीने के ${total} आधिकारिक भाव वाले दिनों में से ${days} दिनों से महंगा।`,
    dataSuffNote: ({ n }) => `इसमें सिर्फ़ ${n} अलग-अलग दिन हैं — इसे मोटा अंदाज़ा ही समझें।`,
    supportLine2Below: ({ amount }) => `इस महीने के आम भाव से ₹${amount} कम।`,
    supportLine2Above: ({ amount }) => `इस महीने के आम भाव से ₹${amount} ज़्यादा।`,
    supportLine2At: "इस महीने के आम भाव के बराबर।",
    divergenceNote: "(इन दोनों में पूरी तरह मेल नहीं है — एक दिन गिनता है, दूसरा रुपये का असली फ़र्क़ नापता है। ऊपर की हेडलाइन के लिए हम दिनों की गिनती वाला तरीक़ा लेते हैं।)",
    goodPriceTomorrow: ({ low, high }) => `अगले आधिकारिक भाव के अनुरूप दुकान का भाव, एक रेंज के रूप में: <strong>₹${low}</strong> – <strong>₹${high}</strong>।`,
    // 2026-11-03, LLM consensus (docs/HINDI_CONTESTED.md round 4); these fell back to English before
    directionUp: ({ pct }) => `भारत का पिछला आधिकारिक भाव तय होने के बाद दुनिया के बाज़ार में सोने का भाव बदला है, इसलिए अगले आधिकारिक भाव के <strong>बढ़ने</strong> की संभावना ज़्यादा है (करीब ${pct}% संभावना)।`,
    directionDown: ({ pct }) => `भारत का पिछला आधिकारिक भाव तय होने के बाद दुनिया के बाज़ार में सोने का भाव बदला है, इसलिए अगले आधिकारिक भाव के <strong>घटने</strong> की संभावना ज़्यादा है (करीब ${pct}% संभावना)।`,
    directionUnclear: () => "भारत का पिछला आधिकारिक भाव तय होने के बाद से दुनिया के बाज़ार में सोने का भाव इतना नहीं बदला कि अगले आधिकारिक भाव के बढ़ने या घटने के बारे में कुछ कहा जा सके।",
    directionWhy: () => "भारत का आधिकारिक भाव दुनिया के बाज़ार में सोने के भाव और रुपये के हिसाब से बदलता है, पर कुछ देर से। हम दुनिया के बाज़ार में सोने के भाव का अंदाज़ा नहीं लगाते।",
    volNoteElevated: ({ z }) => `हाल में सोने के भाव में आम से ज़्यादा उतार-चढ़ाव रहा है। पिछले एक महीने में 5 दिनों के अंदर भाव आम तौर पर करीब ₹${z} ऊपर या नीचे गया।`,
    volNoteCalm: ({ z }) => `हाल में सोने का भाव आम से ज़्यादा टिका रहा है। पिछले एक महीने में 5 दिनों के अंदर भाव आम तौर पर करीब ₹${z} ऊपर या नीचे गया।`,
    volNoteNormal: ({ z }) => `पिछले एक महीने में 5 दिनों के अंदर सोने का भाव आम तौर पर करीब ₹${z} ऊपर या नीचे गया — यह आम चाल के आसपास ही है।`,
    volNoteFallback: ({ z }) => `पिछले एक महीने में 5 दिनों के अंदर सोने का भाव आम तौर पर करीब ₹${z} ऊपर या नीचे गया।`,
    weeklyMovementNote: ({ amount, pairs }) => `पीछे देखें तो सोने का भाव आम तौर पर एक हफ़्ते से अगले हफ़्ते में करीब ₹${amount} बदलता रहा है (${pairs} हफ़्तों की तुलना के आधार पर)।`,
    weeklyMovementSuffAppend: ({ n }) => ` (90 दिनों के इस दायरे में अभी सिर्फ़ ${n} अलग-अलग दिन हैं — इसे मोटा अंदाज़ा ही समझें।)`,

    // ── Reliability (promoted from methodology accordion) ──────────────────────
    // reliabilityCoverage / calibrationConfidenceAppend have no hi entry on purpose (#2400 rule: Hindi falls back to English until reviewed).
    // reliabilityCoverageLive has one (GG 2026-12-06: the range claim must read in Hindi): plain counts, no jargon.
    reliabilityCoverageLive: ({ k, n }) => `यह रेंज ${n} दिन लाइव दिखाई गई; इनमें से ${k} दिन असली भाव रेंज के अंदर रहा।`,
    reliabilityUnknown: "अभी इसका रिकॉर्ड बन रहा है — कुछ समय बाद फिर देखें।",
    eveningForecastOff: "हमारा देर शाम का अनुमान फ़िलहाल बंद है, क्योंकि वह हमारी नियमित जाँच में खरा नहीं उतरा। उसके दोबारा चालू होने तक यह रेंज भारत के सबसे ताज़ा आधिकारिक भाव से बनती है।",
    forecastOffShort: "यह अनुमान फ़िलहाल बंद है।",
    reliabilityDriftRetrain: "हाल के हमारे अनुमान आम से ज़्यादा ग़लत रहे हैं — हम उन्हें सुधार रहे हैं।",

    // ── 90-day band position ────────────────────────────────────────────────────
    band90dCheaper: ({ pct, n }) => `पिछले 90 दिनों में: ${n} दिनों में से ${pct}% दिनों के भाव से सस्ता।`,
    band90dMoreExpensive: ({ pct, n }) => `पिछले 90 दिनों में: ${n} दिनों में से ${pct}% दिनों के भाव से महंगा।`,
    band90dSuffAppend: ({ n }) => ` (इस दायरे में अभी सिर्फ़ ${n} अलग-अलग दिन हैं — इसे मोटा अंदाज़ा ही समझें।)`,

    // ── 30-day trend residual ───────────────────────────────────────────────────
    trendCheapStillFalling: ({ slope }) => `सस्ता है, पर अभी भी गिर रहा है — आज का भाव इस महीने के आम ट्रेंड से काफ़ी नीचे है (रोज़ करीब ₹${slope} की गिरावट)।`,
    trendCheapSteadying: "सस्ता है, और टिक रहा है — हाल की गिरावट के बावजूद आज का भाव इस महीने के आम ट्रेंड के फिर से क़रीब आ गया है।",
    trendFalling: ({ slope }) => `इस महीने भाव रोज़ करीब ₹${slope} घट रहा है।`,
    trendRising: ({ slope }) => `इस महीने भाव रोज़ करीब ₹${slope} बढ़ रहा है।`,
    trendFlat: "इस महीने भाव टिका रहा है, अपने आम ट्रेंड के क़रीब।",

    // ── 90-day support distance ─────────────────────────────────────────────────
    supportCheapAtSupport: ({ low, n }) => `सस्ता है, और 3 महीने के सबसे कम भाव (₹${low}) पर है — पिछले ${n} दिनों में यह इससे नीचे नहीं गया।`,
    supportCheapNotAtSupport: ({ pct, low }) => `सस्ता है, पर 3 महीने के सबसे कम भाव (₹${low}) से अभी ${pct}% ऊपर है।`,
    supportNotCheapAtSupport: ({ low }) => `3 महीने के सबसे कम भाव (₹${low}) पर है, भले ही यह इस महीने के सबसे सस्ते दिनों में नहीं है।`,
    supportNotCheapNotAtSupport: ({ pct, low, n }) => `3 महीने के सबसे कम भाव (₹${low}) से ${pct}% ऊपर (पिछले ${n} दिनों में)।`,
    supportSuffAppend: ({ n }) => ` (90 दिनों के इस दायरे में अभी सिर्फ़ ${n} अलग-अलग दिन हैं — इसे मोटा अंदाज़ा ही समझें।)`,

    // ── State banners ────────────────────────────────────────────────────────────
    bannerIbjaToday: "यह आज का अनुमानित भाव है, जो भारत के आधिकारिक रोज़ के भाव से निकाला गया है — हम इसे अभी दुकान के भाव से मिला नहीं पाए।",
    bannerIbjaCarryForward: ({ weekday }) => `यह एक अनुमानित भाव है, जो ${weekday} के भारत के आधिकारिक भाव (सबसे ताज़ा) से निकाला गया है — हम इसे अभी दुकान के भाव से मिला नहीं पाए।`,
    bannerIbjaTodaySilent: "यह आज का अनुमानित भाव है, जो भारत के आधिकारिक रोज़ के भाव से निकाला गया है।",
    bannerIbjaCarryForwardSilent: ({ weekday }) => `यह एक अनुमानित भाव है, जो ${weekday} के भारत के आधिकारिक भाव (सबसे ताज़ा) से निकाला गया है।`,
    bannerTanishqLongSilent: ({ rel }) => ` हाल में हम Tanishq का बताया भाव पढ़ नहीं पाए — आख़िरी बार सफलतापूर्वक ${rel} देखा था।`,
    bannerFusion: ({ sources }) => `यह दूसरे ज्वेलर्स के भाव (${sources}) पर आधारित अनुमानित भाव है — हम अभी Tanishq या आधिकारिक भाव तक नहीं पहुंच पाए।`,
    bannerStaleConfirmed: ({ rel }) => `ताज़ा भाव नहीं मिल पाया — यह आख़िरी पक्का भाव है, जो ${rel} का है।`,
    unknownTime: "किसी अनजान समय",
    bannerRefreshFailed: ({ rel }) => `रीफ़्रेश नहीं हो पाया — यह आख़िरी अपडेट है, जो ${rel} का है`,
    fusionSourceGrt: "GRT",
    fusionSourceMalabar: "Malabar",
    fusionSourceFallback: "दुकानों का औसत भाव",

    // ── Freshness pill ───────────────────────────────────────────────────────────
    freshnessEstimated: ({ rel }) => `अनुमानित · ${rel}`,
    freshnessEstimatedAria: ({ rel }) => `दुकान के भाव का अनुमान, आधिकारिक भाव ${rel} अपडेट हुआ`,
    freshnessAsOfClose: ({ weekday }) => `${weekday} के बंद भाव के अनुसार`,
    freshnessAsOfCloseAria: ({ weekday }) => `दुकान के भाव का अनुमान, ${weekday} के आधिकारिक भाव से`,
    freshnessConsensus: ({ rel }) => `दुकानों के औसत भाव का अनुमान · ${rel}`,
    freshnessConsensusAria: ({ rel }) => `दुकानों के औसत भाव का अनुमान, ${rel} अपडेट हुआ`,
    freshnessAwaiting: "पहले भाव का इंतज़ार",
    freshnessNotUpdating: ({ rel }) => `अपडेट नहीं हो रहा · ${rel}`,
    freshnessNotUpdatingAria: ({ rel }) => `अपडेट नहीं हो रहा, आख़िरी बार ${rel} अपडेट हुआ`,
    freshnessStale: ({ rel }) => `पुराना · ${rel}`,
    freshnessStaleAria: ({ rel }) => `भाव पुराना है, आख़िरी बार ${rel} अपडेट हुआ`,
    freshnessOkAria: ({ rel }) => `${rel} अपडेट हुआ`,

    // ── Offline banner ───────────────────────────────────────────────────────────
    offlineWithTime: ({ rel }) => `आप ऑफ़लाइन हैं — ${rel} का भाव दिखा रहे हैं`,
    offlineNoData: "आप ऑफ़लाइन हैं — अभी तक कोई भाव लोड नहीं हुआ",

    // ── Hero ──────────────────────────────────────────────────────────────────────
    heroEstimatedRange: ({ low, high }) => `अनुमानित रेंज ₹${low}–₹${high}`,
    heroLabelTanishqLive: ({ when }) => `Tanishq की साइट पर दिया 22 कैरेट भाव, ${when} देखा गया`,
    heroLabelTanishqLastChecked: ({ when }) => `Tanishq की साइट पर दिया 22 कैरेट भाव, आख़िरी बार ${when} देखा गया`,
    heroLabelEstimateIbja: "आज के लिए हमारा अनुमान, भारत के आधिकारिक रोज़ के भाव से",
    heroLabelEstimateFusion: "आज के लिए हमारा अनुमान, दूसरे ज्वेलर्स के बताए भाव पर आधारित",
    heroTanishqLastRate: ({ when, price }) => `Tanishq का बताया भाव, ${when} देखा गया: ₹${price}`,
    heroTanishqOldRate: ({ when, price }) => `Tanishq का बताया भाव, आख़िरी बार ${when} देखा गया: ₹${price} — तब से अपडेट नहीं हुआ`,
    whenToday: ({ time }) => `आज ${time}`,
    whenYesterday: ({ time }) => `बीते कल ${time}`,
    whenOnDate: ({ time, date }) => `${date}, ${time}`,
    sparklineRange: ({ min, max }) => `₹${min} – ₹${max}`,
    sparklineRangeEstimate: ({ min, max }) => `₹${min} – ₹${max} (अनुमान)`,
    sparklineAria: ({ dir, delta }) => `7 दिन का भाव ट्रेंड: ${dir} ₹${delta}`,
    trendDirUp: "बढ़त",
    trendDirDown: "गिरावट",

    // ── History ───────────────────────────────────────────────────────────────────
    historySince: ({ date }) => `${date} से`,
    historyRange: ({ from, to }) => `${from} – ${to}`,
    historyRangeCard: ({ from, to }) => `${from}–${to}`,
    historyNoReadings: "अभी तक कोई भाव दर्ज नहीं हुआ।",
    historyShowMore: ({ n }) => `${n} और दिखाएं`,
    historyShowLess: "कम दिखाएं",

    // ── Chart labels (Chart.js legend/tooltip) ─────────────────────────────────
    chart22kLabel: ({ k = 22 } = {}) => `${k} कैरेट (₹/ग्राम)`,
    chart22kTooltip: ({ value, k = 22 }) => `${k} कैरेट: ₹${value}`,
    chartEstimateLabel: ({ k = 22 } = {}) => `${k} कैरेट अनुमान (₹/ग्राम)`,
    chartEstimateTooltip: ({ value, k = 22 }) => `${k} कैरेट अनुमान: ≈ ₹${value}`,
    chartNoteEstimate: "भारत के आधिकारिक रोज़ के भाव से निकाला अनुमान",
    longHistoryLabel: "महीने का नमूना",
    longHistoryTooltip: ({ value, n, min, max, k = 22 }) => n === 1
      ? `${k} कैरेट अनुमान: ≈ ₹${value} (इस महीने का हमारे पास आधिकारिक भाव वाला सिर्फ़ एक दिन)`
      : `${k} कैरेट अनुमान: ≈ ₹${value}, आधिकारिक भाव वाले ${n} दिनों का बीच का भाव (₹${min} – ₹${max})`,
    longHistoryNote: ({ without, total }) => `जून 2026 से पहले हमारे पास रोज़ के नहीं, बिखरे हुए आधिकारिक भाव वाले दिन ही हैं, इसलिए ये महीने के मोटे अनुमानित नमूने हैं। हर बिंदु उस महीने के हमारे पास मौजूद दिनों का बीच का भाव है (कितने दिन, यह देखने के लिए छूएँ या ऊपर रखें)। ${total} में से ${without} महीनों का कोई डेटा नहीं है, इसलिए उनका बिंदु नहीं है। बिंदु आपस में जुड़े नहीं हैं। जून 2026 से रेखा रोज़ की है।`,
    chartNoteTanishq: "Tanishq का बताया भाव",
    chartWhatHappened: "असली भाव",
    chartFlatHoldEstimate: "हमारा अनुमान",
    chartTooltipLabeled: ({ label, value }) => `${label}: ₹${value}`,
    // 2026-10-09 (item 3): the past-days chart. LLM consensus (three local judges, blind), not native review;
    // see reports/hindi_audit_2026-10/past_days_chart_judgments.json.
    trackRecordHeading: "बीते दिनों की जाँच",
    trackRecordAriaLabel: "बीते दिनों की जाँच में हर दिन अनुमान आधिकारिक भाव से कितना दूर था",
    trackRecordCaption: ({ retro, live } = {}) => {
      const ok = Number.isInteger(retro) && Number.isInteger(live) && retro + live > 0;
      const split = !ok
        ? "कुछ दिन उसी तरीक़े को पुराने आँकड़ों पर दोबारा चलाकर निकाले गए हैं; बाक़ी दिन उस समय किए गए अनुमान हैं।"
        : live === 0
          ? `सभी ${retro} दिन उसी तरीक़े को पुराने आँकड़ों पर दोबारा चलाकर निकाले गए हैं।`
          : retro === 0
            ? `सभी ${live} दिन उस समय किए गए अनुमान हैं।`
            : `इन ${retro + live} दिनों में से ${retro} दिन उसी तरीक़े को पुराने आँकड़ों पर दोबारा चलाकर ${retro === 1 ? "निकाला गया है" : "निकाले गए हैं"}; `
              + (live === 1 ? "बाक़ी 1 दिन उस समय किया गया अनुमान है।" : `बाक़ी ${live} दिन उस समय किए गए अनुमान हैं।`);
      return "बीते दिनों की जाँच: अगले आधिकारिक भाव का अनुमान, उसके बाद आए भाव से हर दिन कितना दूर रहा, ₹ प्रति ग्राम में। लाइन के ऊपर का मतलब अनुमान ज़्यादा था, नीचे का मतलब कम। भरा हुआ बिंदु यानी आधिकारिक भाव अनुमान की रेंज के अंदर आया; खोखला हीरा यानी रेंज से बाहर गया। " + split + " यह पीछे मुड़कर देखना है, आज का अनुमान नहीं।";
    },
    trackRecordChartAriaLabel: "बीते दिनों की जाँच में अनुमान और आधिकारिक भाव का रोज़ का फ़र्क़, रेंज के अंदर या बाहर रहे दिनों के निशान के साथ",
    chartErrInRange: "आधिकारिक भाव रेंज के अंदर",
    chartErrOutRange: "आधिकारिक भाव रेंज के बाहर",
    chartErrTooHigh: ({ value }) => `₹${value} ज़्यादा`,
    chartErrTooLow: ({ value }) => `₹${value} कम`,
    chartErrExact: "बिल्कुल सही",

    // ── Driver context ────────────────────────────────────────────────────────────
    driverHeadline: ({ lead, first, second }) => `${lead} — ${first}, और ${second}।`,
    driverWeekUp: ({ total }) => `इस हफ़्ते सोना करीब ₹${total} महंगा हुआ है`,
    driverWeekDown: ({ total }) => `इस हफ़्ते सोना करीब ₹${total} सस्ता हुआ है`,
    driverPartGoldAdded: ({ gold }) => `दुनिया के बाज़ार में सोने के भाव से करीब ₹${gold} बढ़े`,
    driverPartGoldTookOff: ({ gold }) => `दुनिया के बाज़ार में सोने के भाव से करीब ₹${gold} घटे`,
    driverPartGoldFlat: "दुनिया के बाज़ार में सोने का भाव लगभग टिका रहा",
    driverPartRupeeAdded: ({ inr }) => `कमज़ोर रुपये से करीब ₹${inr} बढ़े`,
    driverPartRupeeTookOff: ({ inr }) => `मज़बूत रुपये से करीब ₹${inr} घटे`,
    driverPartRupeeFlat: "रुपया लगभग टिका रहा",
    driverUpMixed: ({ total }) => `इस हफ़्ते सोना करीब ₹${total} महंगा हुआ है, दुनिया के बाज़ार के भाव और रुपये, दोनों के मिले-जुले असर से।`,
    driverDownMixed: ({ total }) => `इस हफ़्ते सोना करीब ₹${total} सस्ता हुआ है, दुनिया के बाज़ार के भाव और रुपये, दोनों के मिले-जुले असर से।`,
    driverRupeeWeakened: ({ pct, mechanism }) => `रुपया पिछले 30 दिनों में करीब ${pct}% कमज़ोर हुआ है —${mechanism}`,
    driverRupeeStrengthened: ({ pct, mechanism }) => `रुपया पिछले 30 दिनों में करीब ${pct}% मज़बूत हुआ है —${mechanism}`,
    driverMechanismWeaker: " कमज़ोर रुपये से बाहर से आया सोना भारत में महंगा पड़ता है।",
    driverMechanismStronger: " मज़बूत रुपये से बाहर से आया सोना भारत में सस्ता पड़ता है।",
    driverGoldUp: ({ pct }) => `दुनिया के बाज़ार में सोने का भाव (डॉलर में) पिछले 30 दिनों में करीब ${pct}% बढ़ा है।`,
    driverGoldDown: ({ pct }) => `दुनिया के बाज़ार में सोने का भाव (डॉलर में) पिछले 30 दिनों में करीब ${pct}% घटा है।`,
    driverPremiumDominated: "भारत में सोने का भाव दुनिया के भाव और रुपये से जितना समझ आता है, उससे ज़्यादा बदला है — शायद आयात के ख़र्च या यहां त्योहारों की मांग की वजह से।",
    driverAllFlat: "पिछले 30 दिनों में कुछ ख़ास नहीं बदला — दुनिया के भाव, रुपया और यहां की मांग, सब शांत रहे।",
    driverStateUnavailable: "पिछले 30 दिनों में दुनिया के भाव और रुपया शांत रहे हैं — यहां की मांग का डेटा अलग से जांचने के लिए उपलब्ध नहीं है।",

    // ── Error / degrade paths ────────────────────────────────────────────────────
    errPriceUnavailable: "भाव उपलब्ध नहीं",
    errCouldntLoadPrice: "ताज़ा भाव लोड नहीं हो पाया। अपना इंटरनेट जांचें और फिर कोशिश करें।",
    errCouldntLoadHistory: "पुराने भाव लोड नहीं हो पाए।",
    errCouldntLoadMethodology: "यह हिस्सा लोड नहीं हुआ — आम तौर पर इंटरनेट कट जाने से ऐसा होता है। ऊपर दिया आज का सोने का भाव इससे प्रभावित नहीं है। दोबारा कोशिश करने के लिए पेज रीफ़्रेश करें।",

    // ── Relative time (fmtRelative) ──────────────────────────────────────────────
    relJustNow: "अभी-अभी",
    relMinAgo: ({ n }) => `${n} मिनट पहले`,
    relHoursAgo: ({ n }) => `${n} घंटे पहले`,
    relDaysAgo: ({ n }) => `${n} दिन पहले`,

    // ── Page v2 (item 6, flagged OFF) — five-jobs view ───────────────────────────
    pv2AriaLabel: "आज के सोने के भाव पर पांच आसान सवाल",
    pv2Job1Heading: "1. अभी भाव क्या है?",
    pv2SourceEstimate: "एक अनुमान, जो भारत के आधिकारिक भाव और Tanishq के भाव से मिलाकर बनाया गया है।",
    pv2SourceConsensus: "दूसरे ज्वेलर्स के भाव से बना अनुमान — अभी Tanishq और आधिकारिक भाव, दोनों नहीं मिल पाए।",
    pv2SourceConfirmed: "Tanishq पर अभी का पक्का भाव।",
    pv2PriceUnavailable: "अभी दिखाने के लिए कोई भाव नहीं है।",
    pv2Job2Heading: "2. हमें कितना भरोसा है?",
    pv2ConfidenceUnknown: "हमारे पास इतना ताज़ा रिकॉर्ड नहीं है कि बता सकें हमारी रेंज कितनी बार सही रहती है — कुछ समय बाद फिर देखें।",
    pv2Job3Heading: "3. भाव कितना बदल सकता है?",
    pv2RangeOneDay: ({ low, high }) => `अगले कारोबारी दिन तक: ₹${low} से ₹${high} के बीच रहने की संभावना है।`,
    pv2RangeSevenDay: ({ low, high }) => `अगले 7 दिनों में: ₹${low} से ₹${high} के बीच रहने की संभावना है।`,
    pv2RangeOddsClause: ({ frac }) => ` ऐसी रेंज पहले ${frac} सही साबित हुई है।`,
    pv2RangeUnavailable: "आज दिखाने के लिए कोई छोटी अवधि की रेंज नहीं है।",
    pv2Job4Heading: "4. क्या यह अच्छा भाव है?",
    pv2Weekly30dLabel: "पिछले महीने की तुलना में:",
    pv2Weekly90dLabel: "पिछले तीन महीनों की तुलना में:",
    pv2WeeklyLower: ({ count, n }) => `पिछले ${n} हफ़्तों में से ${count} हफ़्तों से कम।`,
    pv2WeeklyHigher: ({ count, n }) => `पिछले ${n} हफ़्तों में से ${count} हफ़्तों से ज़्यादा।`,
    pv2WeeklyAboutSame: ({ n }) => `पिछले ${n} हफ़्तों में से ज़्यादातर के लगभग बराबर।`,
    pv2WeeklyTooLittleData: "यह बताने के लिए अभी हमारे पास काफ़ी हफ़्तों का भाव नहीं है।",
    pv2Job5Heading: "5. मुझे कितना देना होगा?",
    pv2MarkupHeading: "Tanishq का भाव बाज़ार के मुक़ाबले कैसा है",
    pv2MarkupLine: ({ pct, suffix }) => `Tanishq का आज का भाव बाज़ार भाव से करीब ${pct}% ज़्यादा है${suffix}`,
    pv2MarkupSuffixHigher: " — आम से ज़्यादा।",
    pv2MarkupSuffixLower: " — आम से कम।",
    pv2MarkupSuffixUsual: " — लगभग आम।",
    pv2WaitOrBuyHeading: "इंतज़ार करूं या अभी ख़रीदूं?",
    pv2EventWatchHeading: "आने वाली ऐसी बातें जो भाव बदल सकती हैं",

    // ── Narrowing-range card (flag narrowing_range, OFF) -- Hindi per docs/HINDI_GLOSSARY.md ──
    // LLM consensus pending / no native review: strings marked [consensus] reuse the wording of the
    // 2026-12-14 blind checks (docs/design/NARROWING_RANGE_CARD.md); the rest are new in this build.
    nrTitle: "अगला आधिकारिक भाव कहाँ आ सकता है", // [consensus]
    nrUpdated: ({ at }) => `अनुमान ${at} पर जारी`, // NEW (design review 2026-12-20: issue time, not a refresh time)
    nrLead: ({ fix }) => `${fix} के भारत के 22 कैरेट आधिकारिक भाव की अनुमानित रेंज, प्रति ग्राम (ऊपर दिखाए दुकान के भाव की नहीं)।`, // NEW clause reuses cmpBasisEstimate's wording
    nrRowsAria: "अपडेट के समय के हिसाब से अनुमानित रेंज", // [consensus-adjacent: mockup said "रेंज की चौड़ाई"]
    nrRowHours: ({ h }) => `आधिकारिक भाव से ${h} घंटे पहले`, // NEW
    nrLatest: "ताज़ा", // NEW
    nrNote: "आधिकारिक अपडेट जितना पास आता है, भाव के हिलने का समय उतना कम बचता है, इसलिए रेंज आम तौर पर छोटी होती है। यह एक अनुमान है, वादा नहीं।", // [consensus] + NEW "आम तौर पर"
    nrLiveRecord: ({ n, k }) => `पिछले ${n} लाइव दिनों में आधिकारिक भाव ${k} बार आख़िरी अनुमान की रेंज के अंदर रहा।`, // NEW, contested: "लाइव"
    nrLoading: "ताज़ा अनुमान लोड हो रहा है…", // [consensus]
    nrError: "अनुमान अभी लोड नहीं हो सका। ऊपर का भाव प्रभावित नहीं है।", // [consensus]
    nrRetry: "फिर कोशिश करें", // [consensus-adjacent: mockup said "कुछ मिनट बाद फिर कोशिश करें"]
    nrEmpty: "अगले आधिकारिक भाव का अनुमान अभी नहीं है।", // [consensus-adjacent: mockup had "ताज़ा अनुमान"]
    nrEmptyNext: ({ at }) => `अगला अनुमान ${at} के आसपास आएगा।`, // NEW
    nrEmptyNeutral: "अगला अनुमान तैयार होते ही यहाँ दिखेगा।", // NEW
  },
};

// ── Language state + helpers ───────────────────────────────────────────────────

function getLang() {
  // hi/index.html carries data-forced-lang="hi": the URL decides, whatever is stored.
  try {
    const forced = document.documentElement.getAttribute("data-forced-lang");
    if (forced && SUPPORTED_LANGS.includes(forced)) return forced;
  } catch {
    // No document (a test harness): fall through to the stored or browser language.
  }
  try {
    const stored = localStorage.getItem(LANG_STORAGE_KEY);
    if (stored && SUPPORTED_LANGS.includes(stored)) return stored;
  } catch {
    // Storage access can throw (private browsing, disabled storage) — fall through
    // to the navigator.language default below rather than crash on read.
  }
  // First-time visitor, no stored preference: default to Hindi if the browser's
  // language list indicates it, otherwise English. Stored preference (checked
  // above) always wins over this — this branch only runs when nothing is stored.
  try {
    const langs = navigator.languages || [navigator.language || ""];
    if (langs.some(l => l.toLowerCase().startsWith("hi"))) return "hi";
  } catch {
    // navigator.language access failing is not expected, but degrade to English
    // rather than throw during the earliest possible page-load path.
  }
  return "en";
}

let currentLang = getLang();

function setLang(lang) {
  if (!SUPPORTED_LANGS.includes(lang)) return;
  currentLang = lang;
  try {
    localStorage.setItem(LANG_STORAGE_KEY, lang);
  } catch {
    // Best-effort persistence — if storage is unavailable the choice just
    // doesn't survive reload, which is a degraded UX, not a bug.
  }
  document.documentElement.lang = lang;
}

// t(key, params) — look up the active language's entry, call it if it's a
// function, fall back to English if the key is missing from the active
// language's catalogue (never returns a blank string for a real key).
function t(key, params) {
  const entry = STRINGS[currentLang]?.[key] ?? STRINGS.en[key];
  if (entry === undefined) return key; // missing key entirely — surface it, don't hide it
  return typeof entry === "function" ? entry(params) : entry;
}
