// "How accurate is it?" (flag accuracy_by_window): only computed, sane figures from enough live days. Invented numbers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadApp } from "./helpers/load_app.js";

const NOW = Date.parse("2027-01-20T12:00:00Z");
const row = (over = {}) => ({ days: 12, miss: 41, miss_no_change: 63, range_days: 11, range_held: 9, ...over });

function html(windows, { lang = "en", on = true, min = 10 } = {}) {
  const app = loadApp({ nowMs: NOW, lang, globals: { isFeatureOn: (name) => on && name === "accuracy_by_window" } });
  try {
    const fc = { next_fix: { active: true, accuracy: { schema: 1, min_days: min, windows } } };
    return app.pure("accuracyByWindowHtml")(fc);
  } finally {
    app.dispose();
  }
}

test("each window says its days, its miss, the miss of no change, and how often the range held", () => {
  const got = html({ after_us_close: row(), after_morning_rate: row({ miss: 1234, days: 20 }) });
  assert.match(got, /How accurate is it\?/);
  assert.match(got, /over 12 days it missed by ₹41 on average\. Expecting no change missed by ₹63\./);
  assert.match(got, /inside our range on 9 of 11 days/);
  assert.match(got, /over 20 days it missed by ₹1,234/);
  assert.equal(got.match(/<li>/g).length, 2);
  assert.doesNotMatch(got, /buy|sell|undefined|NaN/i);
});

test("in Hindi, no English words but the names", () => {
  const got = html({ after_us_close: row(), after_morning_rate: row(), after_afternoon_rate: row() }, { lang: "hi" });
  assert.equal(got.match(/<li>/g).length, 3);
  assert.deepEqual(got.replace(/<[^>]+>/g, "").match(/[A-Za-z]+/g), ["IBJA"]);
});

test("exactly ten days is enough", () => {
  assert.match(html({ after_us_close: row({ days: 10, range_days: 10 }) }), /over 10 days .* on 9 of 10 days/s);
});

test("nothing while the flag is off, before ten days, or on a figure that is not sane", () => {
  assert.equal(html({ after_us_close: row() }, { on: false }), "");
  for (const min of [3, 9]) assert.equal(html({ after_us_close: row() }, { min }), "");
  assert.equal(html({}), "");
  for (const bad of [{ days: 9 }, { range_days: 9 }, { range_held: 12 }, { miss: null }, { miss: "41" }, { miss: 4.5 }, { miss_no_change: -1 }]) {
    assert.equal(html({ after_us_close: row(bad) }), "", JSON.stringify(bad));
  }
  assert.equal(html({ constructor: row(), other: row() }), "");
});
