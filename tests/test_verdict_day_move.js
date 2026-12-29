// tests/test_verdict_day_move.js -- a flat week next to a big move since the previous day must not read as "Steady".
//
// 2026-12-05: the hero showed "+Rs.445 today" directly above "Steady this week" (the week, on our
// estimate series, was Rs.52 lower). The verdict is flat, the day is not. adjustFlatForDayMove says
// both when the shop rate moved by at least Rs.100 (the verdict's own trend threshold), and the flat
// wording no longer tells anyone what to do ("nothing to react to" is gone, standing no-advice rule).
//
// Run: node --test tests/test_verdict_day_move.js  (from repo root)

import assert from "assert/strict";
import { test } from "node:test";
import { loadApp } from "./helpers/load_app.js";

const app = loadApp();
const computeVerdict = app.pure("computeVerdict");
const adjustFlatForDayMove = app.pure("adjustFlatForDayMove");

const NOW = Date.parse("2026-12-28T09:00:00Z"); // a Monday
const since = (delta, day) => ({ delta, since: `${day}T09:00:00Z` });
const YESTERDAY = "2026-12-27";
const FRIDAY = "2026-12-25";

function dailyRows(prices) {
  const todayIst = new Date(Date.now() + 5.5 * 3600e3).toISOString().slice(0, 10);
  const base = Date.parse(todayIst + "T11:30:00.000Z");
  return prices.map((v, i) => ({
    timestamp: new Date(base - (prices.length - 1 - i) * 86_400_000).toISOString(),
    "22k": v,
  }));
}

// 8 days, the week net -52: a flat verdict (the 5 Dec 2026 shape, in estimate rupees)
const FLAT_WEEK = dailyRows([11784, 11700, 11760, 11700, 11688, 11656, 11914, 11732]);

test("a flat week alone keeps its plain 'Steady' headline and no advice wording", () => {
  const v = computeVerdict(FLAT_WEEK, null);
  assert.equal(v.type, "flat");
  assert.equal(v.headline, "Steady this week");
  assert.doesNotMatch(v.reason, /react/i);
  assert.match(v.reason, /52/);
  assert.deepEqual(adjustFlatForDayMove(v, null), v);
  assert.deepEqual(adjustFlatForDayMove(v, since(99, YESTERDAY), NOW), v);
  assert.deepEqual(adjustFlatForDayMove(v, since(-99, YESTERDAY), NOW), v);
});

test("a flat week with a big up move says both, with both numbers", () => {
  const v = adjustFlatForDayMove(computeVerdict(FLAT_WEEK, null), since(445, YESTERDAY), NOW);
  assert.equal(v.type, "flat");
  assert.notEqual(v.headline, "Steady this week");
  assert.match(v.headline, /big latest change/);
  assert.match(v.reason, /52/);
  assert.match(v.reason, /the shop rate rose ₹445 since yesterday\.$/);
});

test("after a weekend it names the day it is counted from and never says today or yesterday", () => {
  const v = adjustFlatForDayMove(computeVerdict(FLAT_WEEK, null), since(500, FRIDAY), NOW);
  assert.match(v.reason, /rose ₹500 since 25 Dec\.$/);
  assert.doesNotMatch(v.headline + v.reason, /today|yesterday/);
});

test("Hindi names the day too", () => {
  const hi = loadApp({ lang: "hi" });
  const flat = hi.pure("computeVerdict")(FLAT_WEEK, null);
  const line = (day) => hi.pure("adjustFlatForDayMove")(flat, since(-120, day), NOW).reason;
  assert.match(line(YESTERDAY), /दुकान का भाव बीते कल से ₹120 घटा।$/);
  assert.match(line(FRIDAY), /दुकान का भाव 25 दिस॰ से ₹120 घटा।$/);
});

test("a big down move is worded as a fall, at exactly the threshold", () => {
  const v = adjustFlatForDayMove(computeVerdict(FLAT_WEEK, null), since(-100, YESTERDAY), NOW);
  assert.match(v.reason, /fell ₹100/);
});

test("trending verdicts and unusable input pass through unchanged", () => {
  const up = { type: "up", headline: "Getting pricier this week", reason: "Up ₹300 this week." };
  assert.deepEqual(adjustFlatForDayMove(up, since(900, YESTERDAY), NOW), up);
  assert.deepEqual(adjustFlatForDayMove(null, since(900, YESTERDAY), NOW), null);
  const flat = computeVerdict(FLAT_WEEK, null);
  assert.deepEqual(adjustFlatForDayMove(flat, since(NaN, YESTERDAY), NOW), flat);
  assert.deepEqual(adjustFlatForDayMove(flat, since("445", YESTERDAY), NOW), flat);
});

test("the neutral heading replaced the advice question, English and Hindi", async () => {
  const fs = await import("node:fs");
  const i18n = fs.readFileSync(new URL("../i18n.js", import.meta.url), "utf8");
  const html = fs.readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.match(i18n, /goodPriceHeading: "How today's price compares"/);
  assert.match(i18n, /goodPriceHeading: "आज का भाव हाल के भाव से कैसा है"/);
  assert.doesNotMatch(html, /good time to buy/);
  assert.doesNotMatch(i18n, /nothing to react to|कुछ करने की ज़रूरत नहीं/);
});
