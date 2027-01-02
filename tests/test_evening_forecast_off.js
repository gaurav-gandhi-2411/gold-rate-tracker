// What visitors see in the evening while the evening model is switched off (ADR 068; GG, 2027-01-02).
// The range shown then is the latest official rate held, so the switched-off model's live record must not be
// quoted for it, and both pages say that the forecast is off.
// The fixture is what the Python code writes (tests/test_demotion_wired.py compares them).
//
// Run: node --test tests/test_evening_forecast_off.js  (from repo root)

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

import { loadApp } from "./helpers/load_app.js";
import { loadHowWeKnow } from "./helpers/load_how_we_know.js";

const { has_hourly_live: _h, ...OFF } = JSON.parse(fs.readFileSync("tests/fixtures/next_fix_evening_switched_off.json", "utf8"));
const P3_RECORD = { checked: true, coverage_n_live: 36, coverage_live: 0.667 };
const WINDOW = { days: 54, miss: 101, miss_no_change: 112, range_days: 54, range_held: 41 };
const TRACK = { n: 143, direction_accuracy: 0.65, always_up_accuracy: 0.6, direction_gate_ship: true, mae_model: 90, mae_flat: 110, mae_change_pct: -18 };
const ACCURACY = { schema: 1, min_days: 10, windows: { after_us_close: WINDOW, after_morning_rate: { ...WINDOW, days: 12, range_days: 12, range_held: 9 } } };
const off = { ...OFF, demotion: { demoted: true, live_monitor: P3_RECORD }, track_record: TRACK, accuracy: ACCURACY };
const on = { ...off, mode: "after_us_close", demotion: { demoted: false, live_monitor: P3_RECORD } };
const hourly = (live) => ({ ...off, hourly_live: { live, checked: true, coverage_n_live: 12, coverage_live: 0.75 } });
const fcOf = (nf) => ({ headline: { predicted_22k: 12665, lower: 12542, upper: 12788 }, next_fix: nf, predicted_at: new Date().toISOString() });

const SAYS_OFF = { en: /Our evening forecast is switched off for now/, hi: /देर शाम का अनुमान फ़िलहाल बंद है/ };
const SHORT = { en: /This forecast is switched off for now\./, hi: /यह अनुमान फ़िलहाल बंद है।/ };
const P3_COUNT = /\b24\b/; // 0.667 of 36 days

function mainPage(nf, lang) {
  const app = loadApp();
  app.run(`setLang("${lang}")`);
  const readings = Array.from({ length: 30 }, (_, i) => ({ timestamp: new Date(Date.now() - (30 - i) * 86400e3).toISOString(), "22k": 14000 - i * 5 }));
  app.pure("renderModelSignal")(fcOf(nf), readings, null, null, null);
  app.run("isFeatureOn = (f) => f === 'accuracy_by_window'");
  return { card: app.run('document.getElementById("model-signal-body").innerHTML'), rows: app.pure("accuracyByWindowHtml")(fcOf(nf)) };
}

function numbersPage(nf, lang) {
  const ctx = loadHowWeKnow({ nowMs: Date.now(), lang });
  try {
    ctx.renderFullMethodology(fcOf(nf), { backtest_run_at: new Date().toISOString(), mae_5d_avg_naive: 200 }, null, null, null);
    return ctx.element("how-we-know-body").innerHTML;
  } finally {
    ctx.dispose();
  }
}

for (const lang of ["en", "hi"]) {
  test(`${lang}: switched off: the range stays, says what it is, and quotes no record of the switched-off model`, () => {
    const { card, rows } = mainPage(off, lang);
    assert.match(card, /12,542[\s\S]*12,788/);
    assert.match(card, SAYS_OFF[lang]);
    assert.doesNotMatch(card, P3_COUNT);
    assert.doesNotMatch(card, /good-price-direction/);
    const items = rows.split("<li>").slice(1);
    assert.equal(items.length, 2);
    assert.match(items[0], SHORT[lang]); // the evening row says so, the morning row does not
    assert.doesNotMatch(items[1], SHORT[lang]);
    const numbers = numbersPage(off, lang);
    assert.match(numbers, SAYS_OFF[lang]);
    assert.match(numbers, SHORT[lang]);
    assert.doesNotMatch(numbers, P3_COUNT);
  });

  test(`${lang}: switched on: the record is quoted and nothing says "off"`, () => {
    const { card, rows } = mainPage(on, lang);
    const all = card + rows + numbersPage(on, lang);
    assert.match(card, P3_COUNT);
    assert.doesNotMatch(all, SAYS_OFF[lang]);
    assert.doesNotMatch(all, SHORT[lang]);
  });
}

test("daytime: the daytime forecast is another one, so no page calls the range switched off", () => {
  for (const nf of [hourly(true), hourly(false), { ...hourly(true), mode: "after_morning_rate" }]) {
    const { card } = mainPage(nf, "en");
    assert.doesNotMatch(card, SAYS_OFF.en);
    assert.doesNotMatch(card, P3_COUNT);
    assert.doesNotMatch(numbersPage(nf, "en"), SAYS_OFF.en);
  }
});
