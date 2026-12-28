// tests/test_lang_pages.js -- every language that has its own strings file (i18n-<code>.js) is complete and keeps
// every value. A new English string without a translation fails here, unless it is listed with the reason.

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { loadApp } from "./helpers/load_app.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CODES = fs.readdirSync(ROOT).map((f) => /^i18n-(\w+)\.js$/.exec(f)?.[1]).filter(Boolean);

// Not translated, on purpose. pv2..., nr...: features that are switched off (flags page_v2, narrowing_range);
// privacyNote: English on every page.
const ENGLISH_ONLY = /^(pv2\w+|privacyNote)$/;
const LATIN_OK = /Gold Tracker|Tanishq|IBJA|GST|HUID|iPhone|iOS|App Switcher|Add to Home Screen|Share|GRT|Malabar/g;

test("there is at least one such language", () => assert.ok(CODES.includes("ta")));

for (const code of CODES) {
  const app = loadApp({ forcedLang: code, strings: [`i18n-${code}.js`] });
  test.after(() => app.dispose());
  const keys = app.run("Object.keys(STRINGS.en)");
  const own = app.run(`Object.keys(STRINGS.${code})`);

  test(`${code}: every shown string is there, and none is left over`, () => {
    const missing = [...keys].filter((k) => !own.includes(k) && !ENGLISH_ONLY.test(k));
    const extra = [...own].filter((k) => !keys.includes(k));
    assert.deepEqual({ missing, extra }, { missing: [], extra: [] });
  });

  test(`${code}: every value the English shows is shown, once`, () => {
    // firstVisitText is left out below: it has one sentence with values and one without, checked by eye.
    const values = (lang, k) => app.run(`(() => {
      const v = STRINGS.${lang}[${JSON.stringify(k)}];
      if (typeof v !== "function") return v;
      return v(new Proxy({}, { get: (_t, n) => (typeof n === "string" ? "{" + n + "}" : undefined) }));
    })()`).match(/\{\w+\}/g)?.sort().join(" ") ?? "";
    const wrong = [...own].filter((k) => k !== "firstVisitText").filter((k) => values("en", k) !== values(code, k));
    assert.deepEqual(wrong.map((k) => [k, values("en", k), values(code, k)]), []);
  });

  test(`${code}: links go to the same pages as in English`, () => {
    const links = (lang, k) => String(app.run(`(() => { const v = STRINGS.${lang}[${JSON.stringify(k)}];
      return typeof v === "function" ? v({}) : v; })()`)).match(/href="[^"]+"/g)?.sort().join() ?? "";
    for (const k of ["footerBody", "billGstNote", "oldGoldExamples", "oldGoldGstNote"]) {
      assert.equal(links(code, k), links("en", k), k);
    }
  });

  test(`${code}: no English words are left in it`, () => {
    const text = (k) => String(app.run(`(() => { const v = STRINGS.${code}[${JSON.stringify(k)}];
      return typeof v === "function" ? v({}) : v; })()`));
    const left = [...own].map((k) => [k, text(k).replace(/<[^>]*>/g, "").replace(LATIN_OK, "").replace(/undefined|NaN/g, "")])
      .filter(([, s]) => /[A-Za-z]{2,}/.test(s));
    assert.deepEqual(left, []);
  });
}

// A swapped pair ("up" where the English says "down") reads fluently and carries the right values, so only this
// catches it: the word that decides the meaning, per language, checked against docs/TAMIL_GLOSSARY.md.
const MUST_SAY = {
  ta: {
    "உயர்": ["verdictHeadlineUp", "dayWordUp", "silverUp", "driverGoldUp"],
    "குறை": ["verdictHeadlineDown", "dayWordDown", "silverDown", "driverGoldDown", "cmpCheaperThan", "billLower"],
    "அதிகம்": ["cmpPricierThan", "billHigher"],
    "முன்": ["oldGoldFull"],
    "அல்ல": ["footerMuted"], // "this is NOT investment advice"
  },
};

for (const code of CODES) {
  const app = loadApp({ forcedLang: code, strings: [`i18n-${code}.js`] });
  test.after(() => app.dispose());
  test(`${code}: up, down, before and "not advice" are the right way round`, () => {
    assert.ok(MUST_SAY[code], `add the deciding words of ${code} to MUST_SAY`);
    const wrong = [];
    for (const [word, keys] of Object.entries(MUST_SAY[code])) {
      for (const k of keys) {
        const s = app.run(`(() => { const v = STRINGS.${code}[${JSON.stringify(k)}]; return typeof v === "function" ? v({}) : v; })()`);
        if (!String(s).includes(word)) wrong.push([k, word, s]);
      }
    }
    assert.deepEqual(wrong, []);
    // "cheaper than {days} of the {total} days": the two numbers must not trade places
    for (const k of ["proofLineCheaper", "proofLinePricier"]) {
      const s = app.run(`STRINGS.${code}.${k}({ days: 3, total: 20 })`);
      assert.ok(s.indexOf("20") < s.indexOf(" 3 ") && s.includes(" 3 "), s);
    }
  });
}
