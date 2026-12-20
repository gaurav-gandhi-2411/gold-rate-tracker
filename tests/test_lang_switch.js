// tests/test_lang_switch.js -- the Hindi URL /hi/ (docs/design/SEARCH_DISCOVERY.md 3.1, 2026-12-20).
// Loads the REAL i18n.js + app.js (helpers/load_app.js). On /hi/ the page's language is the URL's,
// whatever is stored; the language switch moves between / and /hi/ so the URL stays truthful.

import { test } from "node:test";
import assert from "node:assert/strict";

import { loadApp } from "./helpers/load_app.js";

function withForced(app, value) {
  app.run(
    `document.documentElement = { getAttribute: (n) => (n === "data-forced-lang" ? ${JSON.stringify(value)} : null) }`,
  );
}

test("on /hi/ the language is Hindi even when English is stored", () => {
  const app = loadApp({ lang: "en" });
  try {
    withForced(app, "hi");
    assert.equal(app.run("getLang()"), "hi");
  } finally {
    app.dispose();
  }
});

test("on / the stored language still applies, and an unknown forced value is ignored", () => {
  const app = loadApp({ lang: "hi" });
  try {
    withForced(app, null);
    assert.equal(app.run("getLang()"), "hi");
    withForced(app, "fr");
    assert.equal(app.run("getLang()"), "hi");
  } finally {
    app.dispose();
  }
});

test("on /hi/ the reader can still switch to English in place", () => {
  const app = loadApp({ lang: "en" });
  try {
    withForced(app, "hi");
    app.run('currentLang = getLang(); applyLanguage("en")');
    assert.equal(app.run("currentLang"), "en");
    assert.equal(app.run('localStorage.getItem("lang")'), "en");
  } finally {
    app.dispose();
  }
});
