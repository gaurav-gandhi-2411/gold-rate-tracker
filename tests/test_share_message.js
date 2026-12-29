// tests/test_share_message.js -- the shared message, its WhatsApp link and the header share menu's markup.
// Clicks, keys and the native share sheet are covered in tests/test_share_menu_headless.js.
// Loads the REAL i18n.js + app.js (helpers/load_app.js). The message must carry only what the hero
// shows (figure, its source/time line, the change chip, the date, the link), in the page's language,
// and never the verdict or anything that reads as advice.

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { loadApp } from "./helpers/load_app.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const NOW = Date.parse("2026-09-25T05:10:00Z");
const HOUR = 3_600_000;
const iso = (hoursAgo) => new Date(NOW - hoursAgo * HOUR).toISOString();
const URL_ = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/";

// The latest reading and one 15h before it, on the IST day before.
const tanishqRows = (hoursAgo, value, prev) => [
  { timestamp: iso(hoursAgo + 15), "22k": prev, "24k": value + 1200, "18k": value - 2500 },
  { timestamp: iso(hoursAgo), "22k": value, "24k": value + 1300, "18k": value - 2400 },
];
const tier1 = (value, scrapedH) => ({ price_source: "tanishq_scrape", current_22k: value, scraped_at: iso(scrapedH) });
// Advice-like words that must never reach a forwarded message (EN + HI).
const ADVICE = /\b(buy|sell|good time|wait|invest|cheaper|pricier)\b|खरीद|बेच|सस्ता|महंगा/i;

function rendered(readings, forecast, lang) {
  const app = loadApp({ nowMs: NOW, lang });
  try {
    app.renderHero(readings, forecast);
    const state = app.run("shareState === null ? null : JSON.stringify(shareState)");
    const msg = app.pure("shareMessage");
    const parsed = state === null ? null : JSON.parse(state);
    return {
      state: parsed,
      label: app.element("hero-location").textContent,
      verdict: app.element("verdict-headline").textContent,
      message: parsed === null ? null : msg({ eyebrow: app.run("t('eyebrow')"), date: "25 Sept 2026", ...parsed, url: URL_ }),
    };
  } finally {
    app.dispose();
  }
}

test("message: the figure, its line, the change, the date and the link, in that order", () => {
  const app = loadApp({ nowMs: NOW });
  try {
    const msg = app.pure("shareMessage")({
      eyebrow: "22K gold · per gram", date: "20 Dec 2026", price: 11735, approx: false,
      sourceLine: "Tanishq's listed 22K rate, checked 11:11 AM today", changeLine: "no change today", url: URL_,
    });
    assert.equal(msg, [
      "22K gold · per gram · 20 Dec 2026: ₹11,735",
      "Tanishq's listed 22K rate, checked 11:11 AM today",
      "no change today",
      URL_,
    ].join("\n"));
  } finally {
    app.dispose();
  }
});

test("message: an estimate keeps its ≈, missing lines are skipped, no price leaves only the link", () => {
  const app = loadApp({ nowMs: NOW });
  try {
    const m = app.pure("shareMessage");
    const base = { eyebrow: "E", date: "D", sourceLine: null, changeLine: null, url: URL_ };
    assert.equal(m({ ...base, price: 11700, approx: true }), `E · D: ≈ ₹11,700\n${URL_}`);
    for (const price of [null, undefined, NaN, 0, -5, "11700"]) {
      assert.equal(m({ ...base, price, approx: false }), URL_, String(price));
    }
    assert.equal(m({ ...base, price: 11700, approx: false, url: null }), "E · D: ₹11,700");
  } finally {
    app.dispose();
  }
});

test("WhatsApp link: wa.me click-to-chat with the whole message encoded", () => {
  const app = loadApp({ nowMs: NOW });
  try {
    const href = app.pure("whatsappHref")("22K · ₹11,735 & more\nhttps://x.test/?a=1#b");
    assert.ok(href.startsWith("https://wa.me/?text="));
    assert.equal(decodeURIComponent(href.slice("https://wa.me/?text=".length)), "22K · ₹11,735 & more\nhttps://x.test/?a=1#b");
    assert.ok(!/[\s&#]/.test(href.slice("https://wa.me/?text=".length)), "nothing unencoded");
  } finally {
    app.dispose();
  }
});

for (const lang of ["en", "hi"]) {
  test(`render (${lang}): the message mirrors the hero and never carries the verdict`, () => {
    const r = rendered(tanishqRows(1, 14040, 14000), tier1(14040, 1), lang);
    assert.equal(r.state.price, 14040);
    assert.equal(r.state.approx, false);
    assert.equal(r.state.sourceLine, r.label);
    assert.ok(r.state.changeLine && r.state.changeLine.includes("₹40"), r.state.changeLine);
    assert.ok(r.message.includes("₹14,040") && r.message.endsWith(URL_));
    assert.ok(!r.verdict || !r.message.includes(r.verdict), "verdict must not be shared");
    assert.ok(!ADVICE.test(r.message), r.message);
    if (lang === "hi") assert.match(r.message, /[ऀ-ॿ]/, "Hindi page shares Hindi text");
  });
}

test("render: the change line is exactly the chip's amount and label", () => {
  const r = rendered(tanishqRows(1, 14040, 14000), tier1(14040, 1), "en");
  assert.equal(r.state.changeLine, "+₹40 since yesterday");
  assert.equal(rendered(tanishqRows(1, 14040, 14000), tier1(14040, 1), "hi").state.changeLine, "बीते कल से +₹40");
  assert.equal(r.state.dated, true);
});

test("render: an old Tanishq reading is shared without today's date (its line says when)", () => {
  const r = rendered(tanishqRows(30, 14040, 14000), null, "en");
  assert.equal(r.state.dated, false);
  assert.equal(r.state.changeLine, "+₹40 since 23 Sept", "an undated message never says yesterday");
  assert.ok(r.state.sourceLine, "the source line carries when it was checked");
  const app = loadApp({ nowMs: NOW });
  try {
    const msg = app.pure("shareMessage")({ eyebrow: "E", date: null, price: 14040, approx: false, sourceLine: "L", changeLine: null, url: URL_ });
    assert.equal(msg, `E: ₹14,040\nL\n${URL_}`);
  } finally {
    app.dispose();
  }
});

test("render: readings with no usable figure (kind empty) leave no figure to share", () => {
  const app = loadApp({ nowMs: NOW });
  try {
    const rows = [{ timestamp: iso(1), "22k": null, "24k": null, "18k": null }];
    assert.equal(app.pure("heroDisplayState")(rows, null, NOW).kind, "empty");
    app.renderHero(rows, null);
    assert.equal(app.run("shareState"), null);
  } finally {
    app.dispose();
  }
});

test("render: no readings means no figure to share", () => {
  const r = rendered([], null, "en");
  assert.equal(r.state, null);
});

test("markup: one share control, in the header; the menu ships hidden and is not read out", () => {
  const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
  const header = html.slice(html.indexOf('id="utility-row"'), html.indexOf('id="first-visit-panel"'));
  for (const id of ["share-btn", "share-menu", "share-wa", "share-copy"]) {
    assert.equal(html.split(`id="${id}"`).length, 2, `${id} appears once`);
    assert.ok(header.includes(`id="${id}"`), `${id} is in the header`);
  }
  const menu = html.match(/<div[^>]*id="share-menu"[^>]*>/)[0];
  assert.match(menu, /\shidden(\s|>)/);
  assert.match(menu, /role="menu"/);
  assert.match(menu, /aria-live="off"/);
  const tag = html.match(/<a[^>]*id="share-wa"[^>]*>/)[0];
  assert.match(tag, /target="_blank"/);
  assert.match(tag, /rel="noopener noreferrer"/);
  assert.match(tag, /href="https:\/\/wa\.me\/"/);
});

test("analytics: every share is counted through the consent-checking sender only, by a fixed name", () => {
  const src = ["app.js", "common.js", "tools.js", "silver.js"].map((f) => fs.readFileSync(path.join(ROOT, f), "utf8")).join("\n");
  const calls = [...src.matchAll(/analyticsSend\(\{[^}]*\}\)/g)].map((m) => m[0]);
  assert.deepEqual(calls, ['analyticsSend({ kind: "event", path })']);
  const names = [...src.matchAll(/countShare\("([^"]*)"\)/g)].map((m) => m[1]).sort();
  assert.deepEqual(names, ["share-copy", "share-native", "share-whatsapp"]);
});
