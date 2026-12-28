// tests/test_old_gold.js -- the old-gold exchange arithmetic and its wording (flag old_gold).
// Run: node --test tests/test_old_gold.js  (from repo root)

import assert from "assert/strict";
import { test } from "node:test";
import fs from "node:fs";
import { loadApp } from "./helpers/load_app.js";

const app = loadApp();
const calc = app.pure("computeOldGold");
const src = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
const cut = src.indexOf('oldGoldHeading: "बदलने');
const strings = (text) => Object.fromEntries([...text.matchAll(/^    (oldGold\w+): (.*)$/gm)].map((m) => [m[1], m[2]]));
const en = strings(src.slice(0, cut));
const hi = strings("    " + src.slice(cut));

// 10 g at 11,700 = 117,000; 4% off = 4,680, so 112,320. New piece 200,000 + 3% GST = 206,000
const CASE = { grams: 10, ratePerGram: 11700, cutPct: 4, newPrice: 200000 };

test("the sums, worked by hand", () => {
  assert.deepEqual({ ...calc(CASE) }, { full: 117000, cut: 4680, credit: 112320, gst: 6000, newTotal: 206000, pay: 93680 });
});

test("GST is on the new piece's full price, as in rule 27's own example, not on the difference", () => {
  // phone: 24,000 without exchange, 20,000 with the old phone. GST is on 24,000.
  const r = calc({ grams: 1, ratePerGram: 4000, cutPct: 0, newPrice: 24000 });
  assert.equal(r.gst, 720);
  assert.equal(r.pay, 20000 + 720);
});

test("a deduction from the weight and the same one from the value agree", () => {
  assert.equal(calc(CASE).credit, calc({ ...CASE, grams: 9.6, cutPct: 0 }).credit);
});

test("nothing taken off, everything taken off, and old gold worth more than the new piece", () => {
  assert.equal(calc({ ...CASE, cutPct: 0 }).credit, 117000);
  assert.equal(calc({ ...CASE, cutPct: 100 }).credit, 0);
  assert.equal(calc({ ...CASE, newPrice: 50000 }).pay, 51500 - 112320);
  assert.equal(calc({ grams: 10, ratePerGram: 11700, cutPct: 4 }).newTotal, 0); // no new piece
});

test("bad input names its field and never returns a number", () => {
  const bad = [
    ["grams", 0], ["grams", -1], ["grams", NaN], ["grams", 1e300], ["ratePerGram", 0], ["ratePerGram", Infinity],
    ["cutPct", -1], ["cutPct", 100.1], ["cutPct", NaN], ["newPrice", -1], ["newPrice", NaN], ["newPrice", 1e300],
  ];
  for (const [f, v] of bad) assert.deepEqual({ ...calc({ ...CASE, [f]: v }) }, { error: f }, `${f}=${v}`);
});

test("the published figures are dated examples, never a norm, and the doc quotes them", () => {
  const doc = fs.readFileSync(new URL("../docs/OLD_GOLD_EXCHANGE.md", import.meta.url), "utf8");
  assert.match(doc, /They might deduct 2 to 4 percent of the weight/);
  assert.match(en.oldGoldExamples, /Two published examples, not a norm: in October 2025 .*0%.*22 April 2026.*2 to 4%/);
  assert.match(hi.oldGoldExamples, /दो उदाहरण, कोई आम दर नहीं: अक्टूबर 2025 .*0%.*22 अप्रैल 2026.*2 से 4%/);
  const elsewhere = Object.entries({ ...en }).filter(([k]) => k !== "oldGoldExamples").map(([, v]) => v).join("\n");
  assert.doesNotMatch(elsewhere, /typical|usual|\b[24]%/i);
});

test("every string exists in Hindi with the same numbers and links", () => {
  assert.ok(Object.keys(en).length >= 24, "found the English strings");
  assert.deepEqual(Object.keys(hi).sort(), Object.keys(en).sort());
  const marks = (s) => (s.match(/\$\{\w+\}|https?:[^"]+|\d+%/g) || []).sort();
  for (const k of Object.keys(en)) {
    assert.match(hi[k], /[\u0900-\u097F]/, k);
    assert.deepEqual(marks(hi[k]), marks(en[k]), k);
  }
});

test("no advice, no forecast and no verdict on a shop in either language", () => {
  const all = [...Object.values(en), ...Object.values(hi)].join("\n");
  assert.doesNotMatch(all, /should|must sell|best (time|shop|deal)|refuse|cheat|unfair|good deal|\bwait\b|insist|ask (the|your|for)|don't|धोखा|ठग|सावधान|मांगें|न बेचें|फ़ायदा/i);
});

test("the flag is a plain boolean", () => {
  assert.match(fs.readFileSync(new URL("../flags.js", import.meta.url), "utf8"), /^  old_gold: (true|false),\r?$/m);
});
