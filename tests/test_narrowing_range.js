// tests/test_narrowing_range.js -- the narrowing-range card's pure logic (flag narrowing_range, OFF):
// block validation, bar geometry, local-time labels, the HTML each state builds, and the wording
// rules. No browser; the real app.js/i18n.js are loaded via tests/helpers/load_app.js. The DOM side
// (mounting, Retry, 360 px layout) is tests/test_narrowing_range_headless.js.
//
// Run: node --test tests/test_narrowing_range.js

import { test } from "node:test";
import assert from "node:assert/strict";
import { loadApp } from "./helpers/load_app.js";
import { narrowingBlock } from "./helpers/narrowing_fixture.js";

// 5 min after the fixture's own issued_at (04:30Z), so narrowingBlock(NOW) is the fixture unshifted.
const NOW = Date.parse("2026-12-20T04:35:00Z");
const TZ_IST = "Asia/Kolkata";

function app(lang = "en") {
  return loadApp({ nowMs: NOW, lang });
}
const block = (mutate) => {
  const b = narrowingBlock(NOW);
  if (mutate) mutate(b);
  return b;
};
const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
const build = (ctx, state, tz = TZ_IST) => {
  const p = ctx.pure("narrowingBuildParts")(state, NOW, tz);
  return { ...p, all: ctx.pure("narrowingAssemble")(p) };
};
const dataState = (ctx, b) => ctx.pure("narrowingResolve")({ narrowing: b }, NOW);

test("flag is off in a bare sandbox: narrowingOn() is false and rendering is a no-op", () => {
  const ctx = app();
  assert.equal(ctx.run("narrowingOn()"), false);
  assert.doesNotThrow(() => ctx.run("renderNarrowingCard()")); // flag off: touches nothing
  ctx.dispose();
});

test("validate: the fixture is accepted and normalised", () => {
  const ctx = app();
  const v = ctx.pure("narrowingValidate")(block(), NOW);
  assert.ok(v);
  assert.equal(v.slots.length, 3);
  assert.equal(v.targetKind, "am");
  assert.deepEqual(v.liveRecord, { n: 23, k: 18 });
  assert.equal(v.slots[2].issueMs, v.issuedMs, "the last slot is the current one");
  ctx.dispose();
});

const INVALID = {
  "block missing": () => undefined,
  "block null": () => null,
  "block is an array": () => [],
  "issued_at not ISO": (b) => { b.issued_at = "20 Dec 2026 04:30"; },
  "issued_at has no zone": (b) => { b.issued_at = b.issued_at.replace("Z", ""); },
  "issued_at missing": (b) => { delete b.issued_at; },
  "issued_at 3h01m old": (b) => { Object.assign(b, narrowingBlock(NOW, 3 * 3600000 + 60000)); },
  "issued_at in the future": (b) => { Object.assign(b, narrowingBlock(NOW, -3600000)); },
  "target_kind unknown": (b) => { b.target_kind = "noon"; },
  "target_fix_at before issued_at": (b) => { b.target_fix_at = b.issued_at; },
  "band unknown": (b) => { b.band = "P3"; },
  "unit wrong": (b) => { b.unit = "rs_per_10g"; },
  "slots not an array": (b) => { b.slots = {}; },
  "slot lo is a string": (b) => { b.slots[0].lo = "13852"; },
  "slot lo is NaN": (b) => { b.slots[0].lo = NaN; },
  "slot lo equals hi": (b) => { b.slots[1].hi = b.slots[1].lo; },
  // verifier 2026-12-20: these three were untested
  "slot lo above hi": (b) => { const s = b.slots[1]; [s.lo, s.hi] = [s.hi, s.lo]; },
  "slot hi missing": (b) => { delete b.slots[0].hi; },
  "slot hi is Infinity": (b) => { b.slots[0].hi = Infinity; },
  // markup in any string field is refused before it could reach innerHTML
  "issued_at is markup": (b) => { b.issued_at = "<img src=x onerror=alert(1)>"; },
  "next_issue_at is markup": (b) => { b.next_issue_at = "<script>alert(1)</script>"; },
  "band is markup": (b) => { b.band = "<b>E3c</b>"; },
  "slot centre outside range": (b) => { b.slots[1].centre = b.slots[1].hi + 1; },
  "slot lo zero": (b) => { b.slots[0].lo = 0; },
  "slots out of order": (b) => { b.slots.reverse(); },
  "last slot is not issued_at": (b) => { b.slots.pop(); },
  "hours_to_fix disagrees with the times": (b) => { b.slots[0].hours_to_fix = 3; },
  "hours_to_fix negative": (b) => { b.slots[0].hours_to_fix = -1; },
  "slot issue_at missing": (b) => { delete b.slots[0].issue_at; },
  "next_issue_at malformed": (b) => { b.next_issue_at = "soon"; },
  "live_record absent": (b) => { delete b.live_record; },
  "live_record k > n": (b) => { b.live_record = { n: 5, k: 6 }; },
  "live_record n not an integer": (b) => { b.live_record = { n: 12.5, k: 3 }; },
  "live_record is a string": (b) => { b.live_record = "23/18"; },
};
for (const [name, mutate] of Object.entries(INVALID)) {
  test(`validate refuses: ${name}`, () => {
    const ctx = app();
    const b = name.startsWith("block ") ? mutate() : block(mutate);
    assert.equal(ctx.pure("narrowingValidate")(b, NOW), null);
    ctx.dispose();
  });
}

test("escape: narrowingEsc neutralises every HTML-significant character", () => {
  const ctx = app();
  const esc = ctx.pure("narrowingEsc");
  assert.equal(esc(`<img src="x" onerror='a()'>&`), "&lt;img src=&quot;x&quot; onerror=&#39;a()&#39;&gt;&amp;");
  ctx.dispose();
});

test("validate: exactly 3 h old is still fresh, 3 h and a minute is not", () => {
  const ctx = app();
  assert.ok(ctx.pure("narrowingValidate")(narrowingBlock(NOW, 3 * 3600000), NOW));
  assert.equal(ctx.pure("narrowingValidate")(narrowingBlock(NOW, 3 * 3600000 + 60000), NOW), null);
  ctx.dispose();
});

test("resolve: loading / error / nothing / empty / data", () => {
  const ctx = app();
  const resolve = ctx.pure("narrowingResolve");
  assert.equal(resolve(undefined, NOW).kind, "loading");
  assert.equal(resolve(null, NOW).kind, "error");
  assert.equal(resolve({}, NOW), null, "forecast without a block draws nothing");
  assert.equal(resolve({ narrowing: { garbage: true } }, NOW), null, "malformed block draws nothing");
  assert.equal(resolve({ narrowing: narrowingBlock(NOW, 4 * 3600000) }, NOW), null, "stale block draws nothing");
  const empty = block((b) => { b.slots = []; });
  assert.equal(resolve({ narrowing: empty }, NOW).kind, "empty");
  assert.equal(resolve({ narrowing: block() }, NOW).kind, "data");
  ctx.dispose();
});

test("layout: one absolute axis spans the union of every slot; bars sit at their true positions", () => {
  const ctx = app();
  const v = ctx.pure("narrowingValidate")(block(), NOW);
  const L = ctx.pure("narrowingLayout")(v.slots);
  assert.equal(L.axisLo, 13852);
  assert.equal(L.axisHi, 14148);
  assert.equal(L.rows.length, 3);
  assert.deepEqual(L.rows.map((r) => r.current), [false, false, true]);
  assert.equal(L.rows[0].leftPct, 0);
  assert.equal(L.rows[0].widthPct, 100);
  // the centre moves 14000 -> 14030 -> 14060, so the three centre ticks sit at three different places
  assert.equal(new Set(L.rows.map((r) => r.centrePct)).size, 3);
  assert.ok(L.rows[0].centrePct < L.rows[1].centrePct && L.rows[1].centrePct < L.rows[2].centrePct);
  // the later, narrower range is NOT centred in the axis: it is shifted right by the centre move
  assert.ok(L.rows[2].leftPct > 100 - L.rows[2].leftPct - L.rows[2].widthPct);
  ctx.dispose();
});

test("without a centre the card shows the range only: no tick, no point value", () => {
  const ctx = app();
  const b = block((x) => { for (const s of x.slots) delete s.centre; });
  const { all } = build(ctx, dataState(ctx, b));
  assert.equal((all.match(/<li class="nr-row/g) || []).length, 3);
  assert.equal((all.match(/class="nr-bar/g) || []).length, 3);
  assert.doesNotMatch(all, /nr-tick|null|undefined|NaN/);
  // with a centre each row still has its tick
  assert.equal((build(ctx, dataState(ctx, block())).all.match(/class="nr-tick/g) || []).length, 3);
  // absent is the only accepted "none": a null centre is a broken producer
  assert.equal(ctx.pure("narrowingValidate")(block((x) => { x.slots[0].centre = null; }), NOW), null);
  ctx.dispose();
});

test("layout: same widths, different centres give different bar positions", () => {
  const ctx = app();
  const slots = [
    { issueMs: 1, hoursToFix: 4, lo: 14000, hi: 14100, centre: 14050 },
    { issueMs: 2, hoursToFix: 2, lo: 14050, hi: 14150, centre: 14100 },
  ];
  const L = ctx.pure("narrowingLayout")(slots);
  assert.notEqual(L.rows[0].leftPct, L.rows[1].leftPct);
  assert.equal(L.rows[0].widthPct, L.rows[1].widthPct);
  ctx.dispose();
});

test("time labels: visitor's zone is named; the day appears only when it differs from today", () => {
  const ctx = app();
  const label = ctx.pure("narrowingTimeLabel");
  const nightUtc = Date.parse("2026-12-19T22:15:00Z"); // 03:45 IST on Sat 20 Dec; 17:15 in New York on Sat 19 Dec
  const ist = label(nightUtc, NOW, TZ_IST);
  assert.match(ist, /^03:45 IST$/, "same local day as now in IST: no weekday");
  const ny = label(nightUtc, NOW, "America/New_York"); // now = 23:40 Sat in New York: same day
  assert.match(ny, /^17:15 (GMT-5|EST)$/); // en-IN prints GMT-5 on current ICU; older ICU may print EST
  const yesterdayNy = label(Date.parse("2026-12-19T03:00:00Z"), NOW, "America/New_York");
  assert.match(yesterdayNy, /^Fri 22:00 (GMT-5|EST)$/, "a different local day shows the weekday");
  assert.doesNotMatch(ist, /UTC/, "never a hard-coded UTC clock time");
  ctx.dispose();
});

test("data card (EN): range with both rupee ends, one row per slot, current marked, local times", () => {
  const ctx = app();
  const b = block();
  const { live, all } = build(ctx, dataState(ctx, b));
  const liveText = text(live);
  assert.match(liveText, /Estimated range for India(?:'|&#39;)s official 22K rate at 11:30 IST/);
  // design review 2026-12-20: the card sits next to the shop price, so it says it is not that price
  assert.match(liveText, /not the shop price at the top/);
  assert.match(liveText, /₹ ?14,000 – ₹ ?14,120/, "current range, both ends, five digits");
  assert.equal((all.match(/<li class="nr-row/g) || []).length, 3);
  assert.equal((all.match(/aria-current="true"/g) || []).length, 1);
  assert.match(all, /nr-row nr-row--current/);
  const t = text(all);
  assert.match(t, /03:45 IST/);
  assert.match(t, /06:30 IST/);
  assert.match(t, /10:00 IST/);
  assert.match(t, /7\.8 h before the official rate/);
  assert.match(t, /1\.5 h before the official rate/);
  assert.match(t, /Estimate issued 10:00 IST/);
  // the axis end labels are the union's rupee values
  const axis = all.match(/<div class="nr-axis"[^>]*>(.*?)<\/div>/)[1];
  assert.match(text(axis), /₹ ?13,852.*₹ ?14,148/);
  ctx.dispose();
});

test("data card: aria-live is on the range line only, once", () => {
  const ctx = app();
  const { all } = build(ctx, dataState(ctx, block()));
  assert.equal((all.match(/aria-live=/g) || []).length, 1);
  assert.match(all, /<div class="nr-range-line" aria-live="polite"/);
  assert.doesNotMatch(all, /role="status"|role="alert"/);
  ctx.dispose();
});

test("coverage line: only when live_record.n >= 10", () => {
  const ctx = app();
  const withRecord = (lr) => text(build(ctx, dataState(ctx, block((b) => { b.live_record = lr; }))).all);
  assert.match(withRecord({ n: 23, k: 18 }), /In the last 23 live days the official rate landed inside the latest estimate(?:'|&#39;)s range 18 times\./);
  assert.match(withRecord({ n: 10, k: 8 }), /In the last 10 live days/);
  assert.doesNotMatch(withRecord({ n: 9, k: 9 }), /live days/);
  assert.doesNotMatch(withRecord(null), /live days/);
  ctx.dispose();
});

test("wording: estimate, not a promise; no backtest or accuracy claims; no hard-coded slot times", () => {
  for (const lang of ["en", "hi"]) {
    const ctx = app(lang);
    const all = text(build(ctx, dataState(ctx, block())).all);
    assert.doesNotMatch(all, /guarantee|accurate|forecast to land|backtest|back-test|test on past|past days|world price/i);
    assert.doesNotMatch(all, /22:15|06:30 UTC|10:30|\bUTC\b/, "slot times are the visitor's local ones, never typed");
    ctx.dispose();
  }
  const en = text(build(app(), dataState(app(), block())).all);
  assert.match(en, /Estimated range/);
  assert.match(en, /an estimate, not a promise/i);
});

test("loading: skeleton hidden from assistive tech, the sentence read once, nothing live", () => {
  const ctx = app();
  const { all } = build(ctx, { kind: "loading" });
  assert.match(all, /class="nr-skeleton" aria-hidden="true"/);
  assert.doesNotMatch(all, /aria-live|role="status"|role="alert"|aria-label=/);
  assert.equal((text(all).match(/Loading the latest estimate/g) || []).length, 1);
  ctx.dispose();
});

test("error: role=alert, says the price above is unaffected, has a Retry button", () => {
  const ctx = app();
  const { all } = build(ctx, { kind: "error" });
  assert.match(all, /<p class="nr-state" role="alert">/);
  assert.match(text(all), /The price above is unaffected/);
  assert.match(all, /<button type="button" class="nr-retry" data-nr-retry>Try again<\/button>/);
  assert.doesNotMatch(all, /aria-live/);
  ctx.dispose();
});

test("empty: says when the next estimate is due in local time, else a neutral sentence; never 'world price'", () => {
  const ctx = app();
  const emptyWith = (next) => text(build(ctx, ctx.pure("narrowingResolve")({
    narrowing: block((b) => { b.slots = []; b.next_issue_at = next ? new Date(NOW + 2 * 3600000).toISOString() : null; }),
  }, NOW)).all);
  assert.match(emptyWith(true), /The next estimate is due around 12:05 IST\./);
  assert.match(emptyWith(false), /It will appear here when the next estimate is ready\./);
  assert.doesNotMatch(emptyWith(true) + emptyWith(false), /world price/i);
  ctx.dispose();
});

test("HI: the card has no English leakage (zone abbreviation excepted)", () => {
  const ctx = app("hi");
  const states = [
    dataState(ctx, block()),
    { kind: "loading" },
    { kind: "error" },
    ctx.pure("narrowingResolve")({ narrowing: block((b) => { b.slots = []; b.next_issue_at = null; }) }, NOW),
    ctx.pure("narrowingResolve")({ narrowing: block((b) => { b.slots = []; b.next_issue_at = new Date(NOW + 7200000).toISOString(); }) }, NOW),
  ];
  for (const st of states) {
    const html = build(ctx, st).all;
    const visible = text(html).replace(/\bIST\b|GMT[+-]?\d*(:\d+)?/g, "");
    assert.doesNotMatch(visible, /[A-Za-z]/, `English text in the Hindi ${st.kind} card: ${visible}`);
  }
  const t = text(build(ctx, states[0]).all);
  assert.match(t, /आधिकारिक भाव/);
  assert.match(t, /अनुमानित रेंज/);
  assert.match(t, /वादा नहीं/);
  assert.match(t, /पिछले 23 लाइव दिनों में/);
  assert.match(t, /22 कैरेट/);
  assert.match(t, /दुकान के भाव की नहीं/); // not the shop price above (design review 2026-12-20)
  ctx.dispose();
});
