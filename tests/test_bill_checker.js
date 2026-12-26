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

test("other charges are taxed with the rest", () => {
  assert.equal(check({ ...BILL, other: 1000 }).expected, 132561 + 1030);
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
    ["makingValue", -1], ["makingValue", NaN], ["other", -5], ["billTotal", 0], ["makingUnit", "x"],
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

test("no reading or no rate for the purity gives no comparison", () => {
  assert.equal(ref(22, [], null), null);
  assert.equal(ref(18, [{ ...READING, "18k": null }], null), null);
});

test("the flag ships off", () => {
  assert.match(fs.readFileSync(new URL("../flags.js", import.meta.url), "utf8"), /^  bill_checker: false,\r?$/m);
});
