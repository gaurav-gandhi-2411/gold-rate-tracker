// tests/test_hwk_range_claims.js
// GG 2026-12-06 (B leftovers): while the next-rate model is active, how-we-know.html must not carry
// a test-labelled "band accuracy" section or an unnumbered "covers most moves" line that reads as the
// live range's hit rate; the live k-of-n record is the only number about the range. With the model
// off, the old measured flat-band section stays (it is labelled and dated), and the unnumbered
// "covers most of the usual moves" line is gone in both languages.
//
// Run: node --test tests/test_hwk_range_claims.js  (from repo root)

import { test } from "node:test";
import assert from "node:assert/strict";

import { loadHowWeKnow } from "./helpers/load_how_we_know.js";

const NOW = Date.parse("2026-12-06T12:00:00Z");
const FRESH = new Date(NOW - 5 * 86_400_000).toISOString();
const HEADLINE = { predicted_22k: 12665, lower: 12542, upper: 12788 };
const BASE = { headline: HEADLINE, band_half_width: 123, nominal_coverage: 80 };
const NF = {
  active: true,
  mode: "after_us_close",
  demotion: { live_monitor: { checked: true, coverage_n_live: 31, coverage_live: 19 / 31 } },
};
const BT = {
  backtest_run_at: FRESH,
  n_folds: 266,
  naive_error_recent: { folds_window: 30, pct: 80, n: 30 },
};
const COVERAGE = { coverage: 0.73, n: 63, generated_at_utc: FRESH };

function render(fc, lang) {
  const ctx = loadHowWeKnow({ nowMs: NOW, lang });
  try {
    ctx.renderFullMethodology(fc, BT, null, COVERAGE, null);
    return ctx.element("how-we-know-body").innerHTML;
  } finally {
    ctx.dispose();
  }
}

for (const lang of ["en", "hi"]) {
  test(`${lang}: model active: no test-labelled band section, no unnumbered coverage claim`, () => {
    const html = render({ ...BASE, next_fix: NF }, lang);
    assert.doesNotMatch(html, /Band accuracy|In a test on past weeks|रेंज कितनी सही रही/);
    assert.doesNotMatch(html, /Covers most|ज़्यादातर आम घट-बढ़/);
    assert.match(html, lang === "en" ? /24 of 31|19 of 31/ : /31/); // the live record is still there
  });

  test(`${lang}: model off: the dated flat-band measurement stays; the "most moves" line is gone`, () => {
    const html = render(BASE, lang);
    assert.match(html, lang === "en" ? /Band accuracy \(measured\)/ : /रेंज कितनी सही रही/);
    assert.doesNotMatch(html, /Covers most|ज़्यादातर आम घट-बढ़/);
  });
}
