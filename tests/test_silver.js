// tests/test_silver.js -- the silver page's data checks, age, wording, chart rows, cost sum and shared text.
// Run: node --test tests/test_silver.js  (from repo root)

import assert from "assert/strict";
import { test } from "node:test";
import fs from "node:fs";
import { loadApp } from "./helpers/load_app.js";
import { readSiteJson } from "./helpers/site_data.js";

const app = loadApp();
const validate = app.pure("silverValidate");
const age = app.pure("silverAgeDays");
// The page's own fixture, not data/: the bots rewrite that every few hours. The committed files' shape is
// checked on the real files by tests/test_silver.py::test_the_committed_silver_files.
const committed = () => readSiteJson("silver_rate.json");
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
  assert.equal(Object.keys(en).length, 56);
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
  const file = readSiteJson("silver_history.json");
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

test("against the last 7 and 30 days: averages that include the newest rate, and the lowest of 30 days", () => {
  const f = app.pure("silverCompare");
  const rows = [["2026-10-01", 50000], ["2026-11-23", 90000], ["2026-12-14", 100000], ["2026-12-18", 104000], ["2026-12-21", 102000]];
  const c = f(rows);
  assert.equal(c.day, "2026-12-21");
  assert.equal(c.vs7, 102000 - 102000); // 14, 18 and 21 Dec
  assert.equal(c.vs30, 102000 - 99000); // and 23 Nov; not 1 Oct
  assert.deepEqual([...c.low], ["2026-11-23", 90000]);
  assert.equal(f([["2026-10-01", 50000], ["2026-12-21", 102000]]).vs30, null); // one rate is no average
  assert.equal(f([["2026-12-18", 100], ["2026-12-21", 90]]).low[1], 90);
});

test("the week's line says what happened, from the rate a week before", () => {
  const text = app.pure("silverWeekText");
  assert.equal(text([["2026-12-11", 1], ["2026-12-14", 100000], ["2026-12-18", 7], ["2026-12-21", 102500]]),
    "Over the last week silver rose by ₹2,500 per kg (2.5%), from ₹1,00,000 on 14 Dec to ₹1,02,500 on 21 Dec.");
  assert.match(text([["2026-12-14", 100000], ["2026-12-21", 99990]]), /fell by ₹10 per kg \(<0\.1%\)/);
  assert.match(text([["2026-12-14", 100000], ["2026-12-21", 100000]]), /same rate as a week ago: ₹1,00,000 per kg on 14 Dec and on 21 Dec/);
  assert.match(text([["2026-12-28", 100000], ["2027-01-04", 100100]]), /28 Dec 2026.*4 Jan 2027/); // two years: both are shown
  assert.equal(text([["2026-12-09", 100000], ["2026-12-18", 5], ["2026-12-21", 100100]]), ""); // the last one is 12 days old
});

test("what you would pay: purity, making charge either way, and 3% GST on both", () => {
  const cost = app.pure("silverCost");
  const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} ${b}`);
  let r = cost(10, 100000, { making: 10, unit: "pct" }); // 1000 + 100, GST 33
  near(r.metal, 1000); near(r.making, 100); near(r.gst, 33); near(r.total, 1133);
  r = cost(10, 100000, { making: 25, unit: "perGram" });
  near(r.making, 250); near(r.gst, 37.5); near(r.total, 1287.5);
  near(cost(10, 99900, { purity: 925 }).metal, 925); // IBJA's rate is for 999
  for (const bad of [{ making: -1 }, { making: 101 }, { making: NaN }, { making: 10001, unit: "perGram" }, { purity: 916 }]) {
    assert.equal(cost(10, 100000, bad), null, JSON.stringify(bad));
  }
});

test("the 30-day changes: refused unless sound and recent, and told without a forecast", () => {
  const f = app.pure("silverMoversValidate");
  const now = Date.parse("2026-12-24T08:00:00Z");
  const good = { schema: 1, from: "2026-11-24", to: "2026-12-24", ibja_pct: -3.1, silver_usd_pct: -4.2, usd_inr_pct: 1.2 };
  assert.ok(f(good, now));
  for (const bad of [null, { ...good, schema: 2 }, { ...good, from: "2026-12-24" }, { ...good, to: "2026-12-18" }, { ...good, to: "2026-12-25" },
    { ...good, usd_inr_pct: null }, { ...good, ibja_pct: "1" }, { ...good, silver_usd_pct: 100 }, { ...good, from: "<b>" }]) {
    assert.equal(f(bad, now), null, JSON.stringify(bad));
  }
  const text = app.pure("silverMoversText");
  assert.equal(text(good), "From 24 Nov to 24 Dec, the world price of silver in dollars fell by 4.2%. The rupee weakened by 1.2% against the dollar, "
    + "which adds to the price in India. IBJA's silver rate changed by −3.1% in the same time.");
  assert.match(text({ ...good, silver_usd_pct: 2, usd_inr_pct: -0.4, ibja_pct: 1.6 }), /rose by 2\.0%.*strengthened by 0\.4%.*\+1\.6%/);
  assert.match(text({ ...good, silver_usd_pct: 0, usd_inr_pct: 0, ibja_pct: 0 }), /did not change\. The rupee did not change.*changed by 0\.0%/);
});

test("a shop's listed rate is shown only when sound and at most four days old", () => {
  const f = app.pure("silverShopValidate");
  const now = Date.parse("2026-12-24T08:00:00Z");
  const good = { schema: 1, source: "x", purity: "999", date: "2026-12-24", time: "10:11", per_g: 111 };
  assert.ok(f(good, now) && f({ ...good, date: "2026-12-20" }, now));
  for (const bad of [null, 5, { ...good, schema: 2 }, { ...good, purity: "925" }, { ...good, per_g: 0 }, { ...good, per_g: 1e-6 }, { ...good, per_g: 99999999 }, { ...good, per_g: "111" },
    { ...good, date: "2026-12-19" }, { ...good, date: "2026-12-25" }, { ...good, date: "<b>" }]) {
    assert.equal(f(bad, now), null, JSON.stringify(bad));
  }
  const body = app.pure("silverShopBody")(good, now);
  assert.match(body, /₹111\.00 .*per gram/);
  assert.match(body, /₹1,110\.00 per 10 g · ₹1,11,000 per kg/);
  assert.match(body, /Malabar Gold & Diamonds' listed rate for 999 silver on 24 Dec 2026\. Other shops can list a different rate\./);
  assert.match(body, /Today's rate\. The listing does not say whether GST is included\./);
  assert.match(app.pure("silverShopBody")({ ...good, date: "2026-12-22" }, now), /The latest rate we have read\./);
});
