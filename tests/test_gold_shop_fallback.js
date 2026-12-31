// tests/test_gold_shop_fallback.js -- flag gold_shop_fallback (off): when Tanishq's rate has not been read for over
// 8 hours, another jeweller's listed 22K rate is the headline, named and dated, with our estimate under it.
// Drives the real app.js. Invented rates.
//
// Run: node --test tests/test_gold_shop_fallback.js   (from repo root)
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { loadApp } from "./helpers/load_app.js";

const NOW = Date.parse("2026-09-25T05:10:00Z"); // 10:40 AM in India
const iso = (hoursAgo) => new Date(NOW - hoursAgo * 3_600_000).toISOString();
const rows = (hoursAgo, value = 10000) => [
  { timestamp: iso(hoursAgo + 24), "22k": value - 20, "24k": value + 900, "18k": value - 1800 },
  { timestamp: iso(hoursAgo), "22k": value, "24k": value + 920, "18k": value - 1780 },
];
const ibja = { price_source: "ibja_calibrated", current_22k: 10050, ibja_asof: iso(1), scraped_at: iso(20), est_low: 9990, est_high: 10110 };
const shop = (over = {}) => ({ schema: 1, source: "Malabar Gold & Diamonds, listed rate for 22K gold", karat: "22k", listed_at: iso(0.5), per_g: 10030, ...over });

function withApp(lang, fn) {
  const app = loadApp({ nowMs: NOW, lang });
  try { return fn(app); } finally { app.dispose(); }
}
const state = (readings, fc, s) => withApp("en", (app) => app.pure("heroDisplayState")(readings, fc, NOW, s));

test("a jeweller's rate set after Tanishq's last reading is the headline once that reading is over 8 h old", () => {
  const got = state(rows(20), ibja, shop());
  assert.equal(got.kind, "shop_listed");
  assert.equal(got.price, 10030);
  assert.equal(got.approx, false);
  assert.equal(got.estimate, 10050);
  assert.equal(got.showChange, false);
  assert.equal(got.tanishqLine.key, "heroTanishqLastRate");
});

test("a fresh Tanishq reading always wins", () => {
  assert.equal(state(rows(7.9), ibja, shop()).kind, "tanishq_live");
  assert.equal(state(rows(8.1), ibja, shop()).kind, "shop_listed");
});

test("the rate is refused when it is older than Tanishq's reading, too old, in the future, or implausible", () => {
  for (const [name, bad] of Object.entries({
    "older than Tanishq's": shop({ listed_at: iso(21) }),
    "over 36 h": shop({ listed_at: iso(36.1) }),
    "in the future": shop({ listed_at: iso(-0.2) }),
    "13% off": shop({ per_g: 10050 * 1.13 }),
    "another purity": shop({ karat: "24k" }),
    "text for a number": shop({ per_g: "10030" }),
    "another jeweller": shop({ source: "x" }),
    "no time": shop({ listed_at: undefined }),
    "another schema": shop({ schema: 2 }),
    none: null,
  })) assert.equal(state(rows(20), ibja, bad).kind, "estimate", name);
  // older than 36 h is refused even when Tanishq's reading is older still
  assert.equal(state(rows(80), ibja, shop({ listed_at: iso(37) })).kind, "estimate");
  // nothing of our own to check it against
  assert.equal(state([], null, shop()).kind, "empty");
});

for (const lang of ["en", "hi"]) {
  test(`what the reader sees (${lang}): the jeweller and the time, why, the estimate, Tanishq's last rate; no change line`, () => {
    withApp(lang, (app) => {
      app.run(`goldShop = ${JSON.stringify(shop())}; allReadings = ${JSON.stringify(rows(20))};`);
      app.renderHero(rows(20), ibja);
      const seen = (id) => (app.element(id).hidden ? null : app.element(id).textContent);
      assert.match(String(app.element("hero-price").innerHTML), /10,030/);
      assert.ok(!String(app.element("hero-price").innerHTML).includes("≈"));
      assert.match(seen("hero-location"), /Malabar Gold & Diamonds.*10:10/);
      assert.ok(!/Tanishq/.test(seen("hero-location")));
      assert.notEqual(app.element("hero-shop-note").hidden, true);
      assert.match(seen("hero-estimate-range"), /≈ ₹10,050/);
      assert.match(seen("hero-last-confirmed"), /Tanishq.*₹10,000/);
      assert.equal(app.element("hero-change").hidden, true);
      app.renderStaleBanner(ibja, null);
      assert.equal(app.element("stale-banner").hidden, true); // it would call the headline an estimate
      app.renderFreshness(rows(20), ibja);
      assert.ok(!/estimate|अनुमान/i.test(app.element("freshness-pill").textContent));
      // back to a fresh reading: every trace goes
      app.element("hero-price").hidden = true; // else the change of price is animated, which needs a browser
      app.renderHero(rows(1), ibja);
      for (const id of ["hero-shop-note", "hero-estimate-range", "hero-last-confirmed"]) assert.equal(app.element(id).hidden, true, id);
    });
  });
}

test("off by default: the flag is false and nothing asks for the file", async () => {
  const flags = fs.readFileSync(new URL("../flags.js", import.meta.url), "utf8");
  assert.match(flags, /^ {2}gold_shop_fallback: false,$/m);
  await withApp("en", async (app) => {
    app.run("var asked = []; loadJSON = (u) => { asked.push(u); return Promise.reject(new Error('x')); };");
    assert.equal(await app.run("loadGoldShop()"), null);
    assert.equal(app.run("asked.length"), 0);
    app.run("isFeatureOn = (f) => f === 'gold_shop_fallback';");
    assert.equal(await app.run("loadGoldShop()"), null); // a missing file is no rate, not an error
    assert.equal(app.run("asked[0]"), "data/gold_shop.json");
  });
});

test("a refresh that finds no file drops the rate at once: switching the jeweller off reaches a page that is open", () => {
  const src = fs.readFileSync(new URL("../app.js", import.meta.url), "utf8");
  const refresh = src.slice(src.indexOf("async function refreshData"), src.indexOf("Refresh failed:"));
  assert.match(refresh, /goldShop = await shopPromise;/);
});
