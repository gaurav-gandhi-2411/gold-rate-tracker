// tools.js -- the page /tools/: check a jeweller's bill, and what old gold is worth in an exchange.
// Both left the home page on 2026-12-29 (GG); its old links #bill-section and #oldgold-section lead here.

// ─── BILL CHECKER (flag bill_checker) ─────────────────────────────────────────
// Redoes a jeweller's bill from the numbers printed on it. It answers three questions and nothing
// else: does the bill add up, how does its gold rate compare with this site's rate for the same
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

// This site's rate for a purity, with what it is: 22K may be today's estimate (same gate as the hero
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

// Builds the section. No-op while the flag is off, so a visitor's page has no trace of it. Rebuilt on a language switch; what the reader typed is carried over.
function renderBillChecker() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("bill_checker")) return;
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
  else document.getElementById("tools").append(section);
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

// Builds the section after the bill checker. No-op while the flag is off. Rebuilt on
// a language switch; what the reader typed is carried over.
function renderOldGold() {
  if (typeof isFeatureOn !== "function" || !isFeatureOn("old_gold")) return;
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
  else document.getElementById("tools").append(section);
  section.querySelectorAll("input, select").forEach((el) => {
    if (kept[el.id] !== undefined) el.value = kept[el.id];
    el.addEventListener("input", renderOldGoldResults);
  });
  renderOldGoldResults();
}

// ─── PAGE ─────────────────────────────────────────────────────────────────────

function applyToolsLanguage(lang) {
  setLang(lang);
  applyStaticStrings();
  applyDevanagariFont();
  renderBillChecker();
  renderOldGold();
  const toggle = document.getElementById("lang-toggle");
  if (toggle) toggle.value = lang;
}

if (PAGE === "tools") (async function initTools() {
  applyStaticStrings();
  applyDevanagariFont();
  initLangToggle(applyToolsLanguage);
  initHeaderShadow();
  initShare({ title: () => t("toolsPageTitle"), text: (url) => (url ? `${t("toolsPageTitle")}\n${url}` : t("toolsPageTitle")) });
  renderBillChecker();
  renderOldGold();
  // The sections are built just now, so the browser had nothing to scroll to when it read the link.
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  // Both work without our rate (the reader's own numbers are enough), so a failed load only leaves out the comparison.
  const [readings, forecast] = await Promise.allSettled([load(), loadJSON(FORECAST_URL)]);
  if (readings.status === "fulfilled") allReadings = readings.value;
  else if (typeof Sentry !== "undefined") Sentry.captureException(readings.reason, { extra: { url: DATA_URL } });
  if (forecast.status === "fulfilled") lastForecast = forecast.value;
  renderBillResults();
  renderOldGoldResults();
})();
