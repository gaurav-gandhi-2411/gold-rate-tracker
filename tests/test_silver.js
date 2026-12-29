// tests/test_silver.js -- the silver page's data checks, age, wording, chart rows, cost sum and shared text.
// Run: node --test tests/test_silver.js  (from repo root)

import assert from "assert/strict";
import { test } from "node:test";
import fs from "node:fs";
import { loadApp } from "./helpers/load_app.js";

const app = loadApp();
const validate = app.pure("silverValidate");
const age = app.pure("silverAgeDays");
const committed = () => JSON.parse(fs.readFileSync(new URL("../data/silver_rate.json", import.meta.url), "utf8"));
const src = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
const cut = src.indexOf('silverHeading: "चांदी');
const strings = (text) => Object.fromEntries([...text.matchAll(/^\s*(silver\w+): (.*)$/gm)].map((m) => [m[1], m[2]]));
const en = strings(src.slice(0, cut));
const hi = strings(src.slice(cut));

test("the committed file is one the section shows", () => {
  assert.ok(validate(committed()));
  assert.ok(validate({ ...committed(), change: null }));
});

test("anything else is refused, never half shown", () => {
  for (const bad of [
    null, 7, {}, { schema: 2 }, { date: "24 Dec" }, { date: "2026-13-45" }, { fix: "noon" }, { per_kg: 0 }, { per_kg: "100100" },
    { change: undefined }, { change: { per_kg: null, since: "2026-12-23", since_fix: "pm" } },
    { change: { per_kg: 5, since: "<b>", since_fix: "pm" } }, { change: { per_kg: 5, since: "2026-12-23" } },
    { change: { per_kg: committed().per_kg, since: "2026-12-23", since_fix: "pm" } }, // the rate before would be 0
    { date: "2099-01-01" }, // dated after today
  ]) {
    assert.equal(validate(bad && typeof bad === "object" && Object.keys(bad).length ? { ...committed(), ...bad } : bad), null, JSON.stringify(bad));
  }
});

test("a rate is refused before its own day and shown on it", () => {
  const d = { ...committed(), date: "2026-12-24", change: null };
  assert.equal(validate(d, Date.parse("2026-12-23T18:29:00Z")), null); // 23:59 IST the day before
  assert.ok(validate(d, Date.parse("2026-12-23T18:31:00Z")));
});

test("the age counts IST calendar days", () => {
  assert.equal(age("2026-12-24", Date.parse("2026-12-24T18:29:00Z")), 0); // 23:59 IST
  assert.equal(age("2026-12-24", Date.parse("2026-12-24T18:31:00Z")), 1); // 00:01 IST the next day
  assert.equal(age("2026-12-24", Date.parse("2026-12-30T06:00:00Z")), 6);
});

test("both languages have every string, and none advises or forecasts", () => {
  assert.equal(Object.keys(en).length, 31);
  assert.deepEqual(Object.keys(en), Object.keys(hi));
  for (const v of [...Object.values(en), ...Object.values(hi)]) {
    assert.doesNotMatch(v, /should|buy|sell|cheap|will (rise|fall)|expected|ख़?रीद|बेच|सस्त|बढ़ेगा|गिरेगा/i, v);
  }
  assert.match(en.silverScope, /testing a silver forecast.*only if it does better than .{1,2}no change/);
  assert.match(hi.silverScope, /परख रहे हैं.*तभी हम उसे दिखाएंगे/);
});

test("the rate, its units and the change since the previous day", () => {
  const at = (iso) => Date.parse(iso);
  const show = (over, now) => app.pure("silverBody")({ ...committed(), date: "2026-12-24", fix: "am", per_kg: 100126, ...over }, at(now));
  const change = (per_kg, since, since_fix = "am") => ({ change: { per_kg, since, since_fix } });
  const body = show(change(-2174, "2026-12-23"), "2026-12-24T08:00:00Z");
  assert.match(body, /1,00,126/);
  assert.match(body, /1,001\.26 per 10 g/);
  assert.match(body, /100\.13 per gram/);
  assert.match(body, /Morning rate of 24 Dec/);
  assert.match(body, /↓ ₹2,174 per kg \(2\.1%\) since yesterday</);
  assert.match(show(change(500, "2026-12-23"), "2026-12-24T08:00:00Z"), /↑ ₹500 per kg \(0\.5%\) since yesterday</);
  assert.match(show(change(0, "2026-12-23"), "2026-12-24T08:00:00Z"), /No change since yesterday</);
  assert.match(show(change(5, "2026-12-23"), "2026-12-24T08:00:00Z"), /↑ ₹5 per kg \(<0\.1%\) since yesterday</); // not "0.0%"
  assert.match(show(change(45, "2026-12-23"), "2026-12-24T08:00:00Z"), /\(<0\.1%\)/); // 0.045%
  assert.match(show(change(55, "2026-12-23"), "2026-12-24T08:00:00Z"), /\(0\.1%\)/); // 0.055%
  // after a break, and on the next day, "yesterday" would be wrong: the date is shown
  assert.match(show(change(500, "2026-12-21"), "2026-12-24T08:00:00Z"), /since 21 Dec</);
  assert.match(show(change(500, "2026-12-23"), "2026-12-25T08:00:00Z"), /since 23 Dec</);
  assert.match(show(change(0, "2026-12-21"), "2026-12-24T08:00:00Z"), /No change since 21 Dec</);
  // a change since the same day's morning (a file from before 2026-12-28) or the other rate is not shown
  for (const c of [change(-26, "2026-12-24"), change(-26, "2026-12-24", "pm"), change(-26, "2026-12-23", "pm")]) {
    const got = show(c, "2026-12-24T08:00:00Z");
    assert.doesNotMatch(got, /since|silver-change/);
    assert.match(got, /1,00,126/);
  }
  assert.match(hi.silverPerKg, /प्रति किलो/);
  assert.match(hi.silverSmall, /प्रति 10 ग्राम .* प्रति ग्राम/);
  assert.match(hi.silverUp, /प्रति किलो .*ज़्यादा/);
  assert.match(hi.silverDown, /प्रति किलो .*कम/);
  for (const v of [en, hi]) for (const k of ["silverUp", "silverDown", "silverSame"]) assert.ok(v[k].includes("${since}"), k);
});

// ── the chart's file ──
const history = (rows, over = {}) => ({ schema: 1, source: "IBJA", fix: "pm", unit: "INR per kg", rows, ...over });
const ROWS = [["2026-12-15", 99900], ["2026-12-16", 98600], ["2026-12-17", 100700], ["2026-12-18", 100900]];
const NOW = Date.parse("2026-12-18T12:00:00Z");
const check = (d) => app.pure("silverHistoryValidate")(d, NOW);

test("a sound history is shown as it is, and the committed one is sound", () => {
  assert.deepEqual(check(history(ROWS)), ROWS);
  const file = JSON.parse(fs.readFileSync(new URL("../data/silver_history.json", import.meta.url), "utf8"));
  assert.ok(app.pure("silverHistoryValidate")(file)?.length > 20);
});

test("one wrong row refuses the whole history", () => {
  const at = (i, row) => ROWS.map((r, j) => (j === i ? row : r));
  for (const [why, d] of Object.entries({
    "taken down": history([]), "one day": history(ROWS.slice(0, 1)), "no rows": history(undefined),
    schema: history(ROWS, { schema: 2 }), "the morning rate": history(ROWS, { fix: "am" }),
    "out of order": history([...ROWS].reverse()), "a day twice": history(at(1, ["2026-12-15", 98600])),
    "a weekend": history([["2026-12-13", 99000], ...ROWS]), "a later day": history([...ROWS, ["2026-12-21", 100000]]),
    "a lone spike": history(at(1, ["2026-12-16", 130000])), "a jump at the end": history(at(3, ["2026-12-18", 130000])),
    text: history(at(1, ["2026-12-16", "98600"])), markup: history(at(1, ["<b>", 98600])), zero: history(at(1, ["2026-12-16", 0])), "three fields": history(at(1, ["2026-12-16", 98600, 1])), nothing: null,
  })) assert.equal(check(d), null, why);
});

test("a big move that the next day confirms is real", () => {
  const rows = [["2026-12-15", 99900], ["2026-12-16", 130000], ["2026-12-17", 131000]];
  assert.deepEqual(check(history(rows)), rows);
});

test("a range counts back from the newest rate", () => {
  const rows = app.pure("silverRows");
  assert.deepEqual(rows(ROWS, "all"), ROWS);
  const long = [["2026-11-17", 1], ["2026-11-18", 1], ["2026-12-10", 1], ["2026-12-11", 1], ["2026-12-18", 1]];
  assert.deepEqual(rows(long, "7").map((r) => r[0]), ["2026-12-11", "2026-12-18"]);
  assert.deepEqual(rows(long, "30").map((r) => r[0]), ["2026-11-18", "2026-12-10", "2026-12-11", "2026-12-18"]);
});

test("the axis labels shown days, far enough apart to read, and never one twice", () => {
  const ticks = app.pure("silverTicks");
  assert.deepEqual(ticks([1, 2, 3, 4, 5, 6, 7]), [1, 3, 5, 7]);
  assert.deepEqual(ticks([1, 2]), [1, 2]);
  assert.deepEqual(ticks([1, 2, 30]), [1, 30]);
  assert.deepEqual(ticks([21, 22, 23, 24, 28]), [21, 23, 28]); // the week of Christmas 2026: "23 Dec" and "24 Dec" ran into each other
  assert.deepEqual(ticks([5]), [5]);
});

// ── the forecast (off until ADR 088's look passes) ──
const next = (over = {}, f = {}) => ({
  schema: 1, record: { days: 20, miss_pct: 1.02, no_change_miss_pct: 1.7, held_pct: 81 },
  forecast: { base: { date: "2026-12-24", fix: "pm", per_kg: 100126 }, target: { date: "2026-12-28", fix: "am" }, until: "2026-12-28T12:30:00Z", low: 98000, per_kg: 100500, high: 103000, ...f }, ...over,
});

test("a forecast is shown only when sound, made from the rate on the page, and its rate is not long overdue", () => {
  const of = (file, rate = { date: "2026-12-24", fix: "pm", per_kg: 100126 }, now = "2026-12-25T04:00:00Z") => app.pure("silverNextFor")(file, rate, Date.parse(now));
  assert.equal(of(next()).per_kg, 100500);
  assert.ok(of(next(), undefined, "2026-12-28T12:30:00Z"));
  assert.equal(of(next(), undefined, "2026-12-28T12:31:00Z"), null, "it should have come six hours ago");
  assert.equal(of(next(), { date: "2026-12-25", fix: "pm", per_kg: 100126 }), null, "a newer rate is out");
  assert.equal(of(next(), { date: "2026-12-24", fix: "am", per_kg: 100126 }), null, "the page is behind the forecast");
  assert.equal(of(next(), { date: "2026-12-24", fix: "pm", per_kg: 100127 }), null, "the rate was corrected since");
  for (const bad of [null, false, {}, next({ schema: 2 }), next({ forecast: null }), next({ record: undefined }), next({ record: { days: 20 } }),
    next({}, { low: 101000 }), next({}, { high: 100500 }), next({}, { per_kg: "<b>" }), next({}, { low: null }), next({}, { target: { date: "x", fix: "am" } }),
    next({}, { target: { date: "2026-12-25", fix: "noon" } }), next({}, { target: undefined }), next({}, { base: undefined }),
    next({}, { until: undefined }), next({}, { until: "soon" })]) assert.equal(of(bad), null, JSON.stringify(bad));
  assert.equal(of(next(), false), null);
});

// ── what X grams cost ──
test("the cost of a weight, with 3% GST", () => {
  const cost = app.pure("silverCost");
  const r = cost(50, 100000);
  assert.deepEqual([r.metal, r.gst, r.total].map((x) => Math.round(x * 100) / 100), [5000, 150, 5150]);
  for (const g of [0, -1, NaN, Infinity, 0.0099, 1_000_001, 1e21]) assert.equal(cost(g, 100000), null, String(g));
  assert.equal(cost(50, 0), null);
});

// ── the shared message ──
test("a shared message says what the page shows, and only a title when there is no rate", () => {
  const share = app.pure("silverShareText");
  const d = { ...committed(), date: "2026-12-24", fix: "pm", per_kg: 100126, change: { per_kg: -2174, since: "2026-12-23", since_fix: "pm" } };
  assert.equal(share(d, "https://x.test/silver/", Date.parse("2026-12-24T12:00:00Z")), [
    "Silver rate: ₹1,00,126 per kg", "₹1,001.26 per 10 g · ₹100.13 per gram", "Afternoon rate of 24 Dec 2026",
    "↓ ₹2,174 per kg (2.1%) since yesterday", "https://x.test/silver/",
  ].join("\n"));
  assert.equal(share(false, "https://x.test/silver/"), "Silver rate today in India, per kg and per gram\nhttps://x.test/silver/");
});
