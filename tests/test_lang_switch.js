// tests/test_lang_switch.js -- the Hindi URL /hi/ and the Tamil URL /ta/ (docs/design/SEARCH_DISCOVERY.md 3.1).
// Loads the REAL i18n.js + app.js (helpers/load_app.js), and runs the REAL head script of both
// pages. On /hi/ the page's language is the URL's, whatever is stored; a visit to /hi/ stores Hindi;
// the language switch works in place on both pages (it does not navigate between / and /hi/).

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

import { loadApp } from "./helpers/load_app.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("on /hi/ the language is Hindi even when English is stored", () => {
  const app = loadApp({ lang: "en", forcedLang: "hi" });
  try {
    assert.equal(app.run("getLang()"), "hi");
  } finally {
    app.dispose();
  }
});

test("on / the stored language still applies, and an unknown forced value is ignored", () => {
  for (const forcedLang of [null, "fr"]) {
    const app = loadApp({ lang: "hi", forcedLang });
    try {
      assert.equal(app.run("getLang()"), "hi");
    } finally {
      app.dispose();
    }
  }
});

test("a visit to /hi/ stores Hindi, so / and How we know follow it", () => {
  const app = loadApp({ lang: "en", forcedLang: "hi" });
  try {
    assert.equal(app.run('localStorage.getItem("lang")'), "hi");
  } finally {
    app.dispose();
  }
});

test("on /hi/ the reader can still switch to English in place", () => {
  const app = loadApp({ lang: "en", forcedLang: "hi" });
  try {
    app.run('applyLanguage("en")');
    assert.equal(app.run("currentLang"), "en");
    assert.equal(app.run('localStorage.getItem("lang")'), "en");
  } finally {
    app.dispose();
  }
});

// The inline head script sets <html lang> before first paint; run it from each page as shipped.
function headLang(file, { stored, storageThrows = false, wentTo = [] }) {
  const html = fs.readFileSync(path.join(ROOT, file), "utf8");
  const forced = (/<html[^>]*data-forced-lang="([^"]+)"/.exec(html) || [])[1] ?? null;
  const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
    .map((m) => m[1])
    .find((s) => s.includes("data-forced-lang"));
  assert.ok(script, `${file}: no head script reads data-forced-lang`);
  const root = { lang: "", getAttribute: (n) => (n === "data-forced-lang" ? forced : null) };
  const sandbox = {
    document: { documentElement: root, head: { appendChild() {} }, getElementById: () => null,
      createElement: () => ({}) },
    localStorage: { getItem: () => { if (storageThrows) throw new Error("blocked"); return stored; } },
    navigator: { languages: ["en-IN"], language: "en-IN" },
    location: { search: "?ff=x", hash: "#section-trend", replace: (to) => wentTo.push(to) },
  };
  vm.runInNewContext(script, sandbox);
  return root.lang;
}

test("the head script: /hi/ is Hindi before paint, even with English stored or storage blocked", () => {
  assert.equal(headLang("hi/index.html", { stored: "en" }), "hi");
  assert.equal(headLang("hi/index.html", { stored: null, storageThrows: true }), "hi");
  assert.equal(headLang("index.html", { stored: "hi" }), "hi");
  assert.equal(headLang("index.html", { stored: "en" }), "en");
  assert.equal(headLang("index.html", { stored: null, storageThrows: true }), "en");
});

const tamil = (over = {}) => loadApp({ forcedLang: "ta", strings: ["i18n-ta.js"], ...over });

test("on /ta/ the page is Tamil whatever is stored, and the visit stores Tamil", () => {
  for (const lang of ["en", "hi", "ta"]) {
    const app = tamil({ lang });
    try {
      assert.equal(app.run("currentLang"), "ta");
      assert.equal(app.run('localStorage.getItem("lang")'), "ta");
      assert.equal(app.run('t("shareLabel")'), "பகிர்");
    } finally {
      app.dispose();
    }
  }
});

test("on /ta/ the reader can switch to English or Hindi in place, and back", () => {
  const app = tamil();
  try {
    for (const [lang, share] of [["en", "Share"], ["hi", "शेयर करें"], ["ta", "பகிர்"]]) {
      app.run(`applyLanguage("${lang}")`);
      assert.equal(app.run('t("shareLabel")'), share);
    }
  } finally {
    app.dispose();
  }
});

test("dates, times and ages are written in Tamil on /ta/", () => {
  const nowMs = Date.parse("2026-12-28T12:00:00Z");
  const app = tamil({ nowMs });
  try {
    const relative = app.run('fmtRelative("2026-12-28T08:00:00Z")');
    assert.match(relative, /^4 .*முன்/);
    assert.match(app.run('fmtCheckedWhen("2026-12-27T08:00:00Z")'), /^நேற்று 1:30/);
    assert.match(app.run('weekdayLong(new Date("2026-12-28T08:00:00Z"))'), /திங்கள்/);
    assert.equal(app.run('sinceDayText("2026-12-27", Date.now())'), "நேற்றிலிருந்து");
    assert.match(app.run('sinceDayText("2026-12-24", Date.now())'), /24.* முதல்$/);
  } finally {
    app.dispose();
  }
});

test("the root page sends a reader who chose Tamil to /ta/; the generated pages never do", () => {
  const wentTo = [];
  headLang("index.html", { stored: "ta", wentTo });
  assert.deepEqual(wentTo, ["ta/?ff=x#section-trend"]);
  assert.equal(headLang("ta/index.html", { stored: "en", wentTo }), "ta");
  assert.equal(headLang("ta/index.html", { stored: "ta", wentTo }), "ta"); // no redirect loop
  assert.equal(headLang("hi/index.html", { stored: "ta", wentTo }), "hi");
  headLang("index.html", { stored: "en", wentTo });
  assert.equal(wentTo.length, 1);
});
