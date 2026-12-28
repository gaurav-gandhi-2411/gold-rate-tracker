// tests/test_bill_checker.js -- the bill checker's arithmetic and reference rate (flag bill_checker, OFF).
// Run: node --test tests/test_bill_checker.js  (from repo root)

import assert from "assert/strict";
import { test } from "node:test";
import fs from "node:fs";
import { loadApp } from "./helpers/load_app.js";

const app = loadApp();
const check = app.pure("computeBillCheck");
const ref = app.pure("billReferenceRate");
const cost = app.pure("computePurchaseCost");

// 10 g at 11,700: gold 117000; making 10% = 11700; GST 3% of 128700 = 3861; total 132561
const BILL = { grams: 10, ratePerGram: 11700, makingValue: 10, makingUnit: "pct", other: 0, billTotal: 132561 };

test("a correct bill adds up, line by line", () => {
  const r = check(BILL);
  assert.deepEqual(
    { goldValue: r.goldValue, making: r.making, gst: r.gst, expected: r.expected, gap: r.gap, addsUp: r.addsUp },
    { goldValue: 117000, making: 11700, gst: 3861, expected: 132561, gap: 0, addsUp: true },
  );
});

test("it gives the same total as the page's own calculator", () => {
  assert.equal(check(BILL).expected, cost({ ratePerGram: 11700, grams: 10, makingPct: 10 }).total);
});

test("the three ways of quoting the same making charge agree", () => {
  for (const [makingValue, makingUnit] of [[10, "pct"], [1170, "perGram"], [11700, "total"]]) {
    const r = check({ ...BILL, makingValue, makingUnit });
    assert.equal(r.expected, 132561, makingUnit);
    assert.ok(Math.abs(r.makingPct - 10) < 1e-9, makingUnit);
  }
});

test("the tax department's own example: Rs 28,000 gold + Rs 2,000 making is 3% of 30,000 (FAQ, question 7)", () => {
  const r = check({ grams: 10, ratePerGram: 2800, makingValue: 2000, makingUnit: "total", billTotal: 30900 });
  assert.deepEqual([r.gst, r.expected, r.addsUp], [900, 30900, true]);
});

test("stones are taxed with the rest; hallmarking as the bill shows it", () => {
  assert.equal(check({ ...BILL, stones: 1000 }).expected, 132561 + 1030);
  assert.equal(check({ ...BILL, other: 1000 }).expected, 132561 + 1030);
  assert.equal(check({ ...BILL, other: 1000, otherGst: "with" }).expected, 132561 + 1030);
  assert.equal(check({ ...BILL, other: 1000, otherGst: "own" }).expected, 132561 + 1000); // never taxed twice
  assert.equal(check({ ...BILL, other: 1000, otherGst: "own" }).gst, 3861);
});

test("a bill that taxes making at 5% is recognised, and nothing else is", () => {
  // making 11,700: 5% instead of 3% adds Rs 234
  assert.equal(check({ ...BILL, billTotal: 132561 + 234 }).makingAtJobRate, true);
  for (const gap of [0, 200, 2439, -234]) assert.equal(check({ ...BILL, billTotal: 132561 + gap }).makingAtJobRate, false, `gap ${gap}`);
  // a small making charge: 5% would add Rs 20 or less, which rounding could explain
  assert.equal(check({ ...BILL, makingValue: 1000, makingUnit: "total", billTotal: (118000 * 1.03) + 20 }).makingAtJobRate, false);
});

test("a gap is signed, and only rounding (Rs 10) is forgiven", () => {
  assert.equal(check({ ...BILL, billTotal: 132571 }).addsUp, true);
  assert.equal(check({ ...BILL, billTotal: 132572 }).addsUp, false);
  assert.equal(check({ ...BILL, billTotal: 135000 }).gap, 2439);
  assert.equal(check({ ...BILL, billTotal: 130000 }).gap, -2561);
});

test("bad input names its field and never returns a number", () => {
  const bad = [
    ["grams", 0], ["grams", -1], ["grams", NaN], ["ratePerGram", 0], ["ratePerGram", Infinity],
    ["makingValue", -1], ["makingValue", NaN], ["other", -5], ["stones", -1], ["stones", NaN], ["otherGst", "x"], ["billTotal", 0], ["makingUnit", "x"],
  ];
  for (const [field, v] of bad) assert.deepEqual(check({ ...BILL, [field]: v }), { error: field }, `${field}=${v}`);
});

const READING = { timestamp: "2026-12-26T11:13:37.313Z", "22k": 11715, "24k": 12780, "18k": 9585 };

test("the reference is Tanishq's reading when the page shows it", () => {
  const live = { price_source: "tanishq_scrape", current_22k: 11715 };
  assert.deepEqual({ ...ref(22, [READING], live) }, { rate: 11715, estimate: false, timestamp: READING.timestamp });
  assert.equal(ref(18, [READING], live).rate, 9585);
});

test("only 22K ever uses the estimate; 24K and 18K stay Tanishq's last reading", () => {
  const est = { price_source: "ibja_calibrated", current_22k: 11729 };
  assert.deepEqual([ref(22, [READING], est).rate, ref(22, [READING], est).estimate], [11729, true]);
  assert.deepEqual([ref(24, [READING], est).rate, ref(24, [READING], est).estimate], [12780, false]);
});

test("a latest reading that is itself an estimate is called one, for every purity", () => {
  const derived = { ...READING, source: "ibja_calibrated" };
  for (const k of [22, 24, 18]) assert.equal(ref(k, [derived], null).estimate, true, `${k}K`);
  for (const k of [22, 24, 18]) assert.equal(ref(k, [READING], null).estimate, false, `${k}K`);
});

test("no reading or no rate for the purity gives no comparison", () => {
  assert.equal(ref(22, [], null), null);
  assert.equal(ref(18, [{ ...READING, "18k": null }], null), null);
});

test("every bill string exists in Hindi with the same numbers and links", () => {
  const src = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
  const lines = (lang) => Object.fromEntries([...lang.matchAll(/^    (bill\w+): (.*)$/gm)].map((m) => [m[1], m[2]]));
  const cut = src.indexOf('billHeading: "ज्वेलर');
  const [en, hi] = [lines(src.slice(0, cut)), lines("    " + src.slice(cut))];
  assert.ok(Object.keys(en).length >= 30, "found the English strings");
  assert.deepEqual(Object.keys(hi).sort(), Object.keys(en).sort());
  const marks = (s) => (s.match(/\$\{\w+\}|https?:[^"]+|\d+%/g) || []).sort();
  for (const k of Object.keys(en)) {
    assert.match(hi[k], /[\u0900-\u097F]/, k);
    assert.deepEqual(marks(hi[k]), marks(en[k]), k);
  }
});

test("no advice and no verdict on the seller in either language", () => {
  const src = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
  const bill = src.split("\n").filter((l) => /^    bill\w+:/.test(l)).join("\n");
  assert.doesNotMatch(bill, /should|must pay|refuse|overcharg|cheat|unfair|ask (the|your|for|what)|don't (buy|pay)|धोखा|लूट|ठग|सावधान|मांगें|न खरीदें/i);
});

test("exactly Rs 10 apart still adds up on a very large bill; a slip of the keyboard is refused", () => {
  const big = { grams: 310.878, ratePerGram: 132611.9, makingValue: 673.1, makingUnit: "perGram", stones: 57321.55, other: 616.22 };
  assert.equal(check({ ...big, billTotal: 42738121.36 }).addsUp, true);
  for (const f of ["grams", "ratePerGram", "makingValue", "stones", "other", "billTotal"]) {
    assert.deepEqual(check({ ...BILL, [f]: 1e300 }), { error: f });
  }
});

test("the making charge is a % of the gold alone, not of the stones", () => {
  assert.equal(check({ ...BILL, stones: 50000 }).makingPct, check(BILL).makingPct);
});

test("more and less are the right way round, and the promises on the page stay on it, in both languages", () => {
  const src = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
  const all = (k) => [...src.matchAll(new RegExp(`^    ${k}: (.*)$`, "gm"))].map((m) => m[1]);
  const want = {
    billHigher: [/ more than /, /ज़्यादा है/], billLower: [/ less than /, /कम है/],
    billRateHigher: [/ above /, /ज़्यादा।/], billRateLower: [/ below /, /कम।/],
    billIntro: [/Nothing you type leaves your device/, /बाहर नहीं जाता/],
    billScope: [/does not cover loose stones, or making charged on gold you bring yourself/, /शामिल नहीं/],
    billOtherRowOwnGst: [/GST included/, /GST के साथ/],
  };
  for (const [k, res] of Object.entries(want)) {
    const got = all(k);
    assert.equal(got.length, 2, k);
    res.forEach((re, i) => assert.match(got[i], re, k));
  }
});

test("the flag is a plain boolean", () => {
  assert.match(fs.readFileSync(new URL("../flags.js", import.meta.url), "utf8"), /^  bill_checker: (true|false),\r?$/m);
});
