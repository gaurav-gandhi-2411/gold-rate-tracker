// tests/test_silver.js -- the silver section's data check, age and wording (flag silver_rate).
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
  ]) {
    assert.equal(validate(bad && typeof bad === "object" && Object.keys(bad).length ? { ...committed(), ...bad } : bad), null, JSON.stringify(bad));
  }
});

test("the age counts IST calendar days", () => {
  assert.equal(age("2026-12-24", Date.parse("2026-12-24T18:29:00Z")), 0); // 23:59 IST
  assert.equal(age("2026-12-24", Date.parse("2026-12-24T18:31:00Z")), 1); // 00:01 IST the next day
  assert.equal(age("2026-12-24", Date.parse("2026-12-30T06:00:00Z")), 6);
});

test("both languages have every string, and none advises or forecasts", () => {
  assert.equal(Object.keys(en).length, 13);
  assert.deepEqual(Object.keys(en), Object.keys(hi));
  for (const v of [...Object.values(en), ...Object.values(hi)]) {
    assert.doesNotMatch(v, /should|buy|sell|cheap|will (rise|fall)|expected|ख़?रीद|बेच|सस्त|बढ़ेगा|गिरेगा/i, v);
  }
  assert.match(en.silverScope, /no forecast/);
  assert.match(hi.silverScope, /कोई अनुमान नहीं/);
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
