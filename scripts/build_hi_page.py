"""Build every page but the main one from index.html, and the sitemap: hi/ (the main page's Hindi
URL, docs/design/SEARCH_DISCOVERY.md 3.1), and tools/ and silver/ in each language (SUB_PAGES).

    python scripts/build_hi_page.py          # write them all
    python scripts/build_hi_page.py --check  # exit 1 if any is not what this would write

A sub page keeps the main page's head, header and service-worker code, so those exist once; its own body is in
SUB_PAGES. A language page is the same app, so it is generated rather than hand-kept: every change to index.html
(a build-tag bump, a new tag) reaches it by re-running this script, and tests/test_hindi_url.py fails
if anybody forgets. What differs:

- <html lang="hi" data-forced-lang="hi">: the head script and i18n.js show Hindi whatever is stored.
- <base href="../"> (deeper for a sub page): every relative URL (scripts, styles, data fetches, links) resolves to the site
  root, so the one copy of each file serves both pages.
- The title, description and social tags are the audited Hindi pageTitle / pageDescription
  (docs/HINDI_GLOSSARY.md; no new string is introduced here).
- Every data-i18n text that is a plain string is written in the page's language, so a reader without JavaScript,
  or a search engine that does not run it, gets a page in one language.
- canonical and og:url point at the page itself. The hreflang links are already in index.html and are copied
  unchanged, so both pages carry the same reciprocal set.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "index.html"
HOME = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
# Each page's language and the file its strings are in.
STRINGS_FILE = {"hi": "i18n.js"}


# A page of its own at /<name>/ (and /hi/<name>/): its script, and what replaces the main page's body.
# Text: t("<name>PageTitle"), t("<name>PageDescription") and the data-i18n keys used here.
SUB_PAGES = {
    "tools": {
        "script": "tools.js",
        "body": """\
    <main class="sub-page">
      <a class="back-link" href="./" data-lang-href=""><span aria-hidden="true">←&nbsp;</span><span data-i18n="toolsBack">Today's gold rate</span></a>
      <h1 data-i18n="toolsHeading">Check a bill, or an old-gold exchange</h1>
      <!-- Both calculators are built by tools.js. -->
      <div id="tools"></div>
      <footer class="site-footer">
        <p class="muted" data-i18n="footerMuted">Not financial advice. Rates are indicative.</p>
      </footer>
    </main>
""",
    },
    "silver": {
        "script": "silver.js",
        "chart": True,
        "metal": "silver",
        # --ink of the silver tokens (style.css), dark and light: the browser's own bar, before the CSS is there
        "ink": ("#14171B", "#F3F5F8"),
        "image": "og-silver.png",
        "nav": True,  # index.html's own section bar: the body has the same four sections
        "body": """\
    <main class="sub-page" data-loading>
      <section id="section-home" aria-labelledby="silver-heading">
      <h1 id="silver-heading" data-i18n="silverHeading">Silver rate</h1>
      <p class="section-karat-note" id="silver-source" data-i18n="silverSource">Silver 999, from IBJA, the jewellers' association whose gold rates we also use. Without GST.</p>
      <!-- Everything with a number in it is filled in by silver.js. -->
      <div class="calculator-card silver-card" id="silver-shop" aria-live="polite" hidden></div>
      <div class="calculator-card silver-card" id="silver-body" aria-live="polite"></div>
      </section>

      <section class="comparison-section silver-compare" id="silver-compare" aria-label="How today's price compares to recent averages" data-i18n-attr="aria-label:comparisonAriaLabel" hidden></section>

      <section class="driver-context-section" id="silver-movers" aria-labelledby="silver-movers-heading" hidden>
        <h2 id="silver-movers-heading" data-i18n="driverHeading">What's moving the price?</h2>
        <div class="driver-context-card" id="silver-movers-body"></div>
      </section>

      <section class="chart-section" id="section-trend" aria-labelledby="silver-chart-heading" hidden>
        <div class="chart-header">
          <h2 id="silver-chart-heading" data-i18n="priceTrendHeading">Price trend</h2>
          <div class="range-toggle" role="tablist" aria-label="Chart time range" data-i18n-attr="aria-label:rangeToggleAriaLabel">
            <button data-range="7" role="tab" aria-selected="false">7d</button>
            <button data-range="30" class="active" role="tab" aria-selected="true">30d</button>
            <button data-range="all" role="tab" aria-selected="false" data-i18n="rangeAll">All</button>
          </div>
        </div>
        <p class="section-karat-note chart-source-note" id="silver-chart-note"></p>
        <div class="chart-wrap">
          <canvas id="silver-chart" role="img" aria-label="Silver price chart" data-i18n-attr="aria-label:silverChartLabel"></canvas>
        </div>
      </section>

      <section class="calculator-section" id="silver-pay" aria-labelledby="silver-calc-heading">
        <h2 id="silver-calc-heading" data-i18n="calcHeading">How much would you pay?</h2>
        <div class="calculator-card">
          <div class="calc-inputs">
            <div class="calc-input-group">
              <label for="silver-grams" data-i18n="calcGramsLabel">Grams</label>
              <input type="number" id="silver-grams" class="calc-input" inputmode="decimal" min="0" step="any" autocomplete="off">
            </div>
            <div class="calc-input-group">
              <label for="silver-purity" data-i18n="billKaratLabel">Purity</label>
              <select id="silver-purity" class="calc-input">
                <option value="999" data-i18n="silverPurity999">999 (99.9% pure)</option>
                <option value="925" data-i18n="silverPurity925">925 (92.5% pure)</option>
              </select>
            </div>
            <div class="calc-input-group">
              <label for="silver-making" data-i18n="calcCustomValueLabel">Making charge</label>
              <input type="number" id="silver-making" class="calc-input" inputmode="decimal" min="0" step="any" autocomplete="off">
            </div>
            <div class="calc-input-group">
              <label for="silver-making-unit" data-i18n="billMakingUnitLabel">How making is charged</label>
              <select id="silver-making-unit" class="calc-input">
                <option value="pct" data-i18n="silverMakingPct">% of silver value</option>
                <option value="perGram" data-i18n="calcMakingModePerGram">₹ per gram</option>
              </select>
            </div>
          </div>
          <div id="silver-cost" aria-live="polite"></div>
          <p class="calc-disclaimer" data-i18n="silverCalcNote">At IBJA's rate. GST is 3% on the silver and the making charge together. A shop can add its own margin. Leave the making charge empty if there is none.</p>
        </div>
      </section>

      <section class="history-section" id="section-history" aria-labelledby="silver-history-heading" hidden>
        <h2 id="silver-history-heading" data-i18n="historyHeading">History</h2>
        <p class="section-karat-note chart-source-note" data-i18n="silverChartNote">IBJA's afternoon rate, ₹ per kg, without GST.</p>
        <div class="history-wrap">
          <table class="history history-table silver-history">
            <thead>
              <tr>
                <th scope="col" data-i18n="thWhen">When</th>
                <th scope="col" class="num" data-i18n="silverPerKg">per kg</th>
                <th scope="col" class="num" data-i18n="thDelta">Change</th>
              </tr>
            </thead>
            <tbody id="silver-history-body"></tbody>
          </table>
        </div>
        <button type="button" class="history-show-all" id="silver-history-more" hidden></button>
      </section>

      <section class="calculator-section" id="section-info" aria-labelledby="silver-facts-heading">
        <h2 id="silver-facts-heading" data-i18n="silverFactsHeading">About this rate</h2>
        <ul class="silver-facts">
          <li data-i18n="silverFact999">999 silver is 99.9% pure. This is a rate for the metal, not the price of a coin or an ornament in a shop.</li>
          <li data-i18n="silverFact925">Many silver ornaments are 925, which is 92.5% pure, so each gram holds less silver.</li>
          <li data-i18n="silverFactDays">IBJA publishes a morning and an afternoon rate, Monday to Friday, except on holidays. The chart, the table and the comparisons use the afternoon rate. We never fill in a day that has no rate.</li>
          <li data-i18n="silverFactCheck">We read IBJA's page several times a day. A rate that moves more than 15% in one step is shown only after the rate of a later day confirms it.</li>
          <li data-i18n="silverScope">A shop's price can be different: GST and any making charge come on top. We are testing a silver forecast. We will show it only if it does better than "no change" on new days.</li>
        </ul>
      </section>

      <footer class="site-footer">
        <p class="muted" data-i18n="footerMuted">Not financial advice. Rates are indicative.</p>
      </footer>
    </main>
""",
    },
}


def url_path(code: str, page: str) -> str:
    """The page's folder from the site root: "", "hi/", "tools/", "hi/tools/"."""
    return ("" if code == "en" else f"{code}/") + (f"{page}/" if page else "")


def page_strings(code: str, text: str, page: str = "") -> dict[str, str]:
    """pageTitle and pageDescription of one page in one language (plain string literals)."""
    block = text[text.index(f"\n  {code}: {{") :]
    out = {}
    for key in ("pageTitle", "pageDescription"):
        name = page + key[0].upper() + key[1:] if page else key
        m = re.search(rf'\n +{name}: ("(?:[^"\\]|\\.)*"),', block)
        if m is None:
            raise ValueError(f"{STRINGS_FILE[code]}: {code} {name} is not a plain string literal")
        out[key] = json.loads(m.group(1))
    return out


def fill_text(code: str, strings: str, page_html: str) -> str:
    """The data-i18n texts in the page's language, as applyStaticStrings() in app.js writes them. Of a string
    built by a function (it carries a number), the text it has before the number arrives; with none, left as it is."""
    block = strings[strings.index(f"\n  {code}: {{") :]

    def fill(m: re.Match[str]) -> str:
        no_number_yet = r"(?:\(params\) => params\n +\? `[^`]*`\n +: )?"
        said = re.search(rf'\n +{m.group(2)}: {no_number_yet}("(?:[^"\\]|\\.)*"),', block)
        if said is None:
            return m.group(0)
        return m.group(1) + html.escape(json.loads(said.group(1)), quote=False) + m.group(4)

    return re.sub(r'(<(?:[^<>]*) data-i18n="(\w+)"[^<>]*>)([^<]*)(</)', fill, page_html)


def _sub_once(pattern: str, repl: str, text: str) -> str:
    new, n = re.subn(pattern, lambda _m: repl, text, count=1)
    if n != 1:
        raise ValueError(f"index.html: expected exactly one match for {pattern!r}")
    return new


def alternates(page: str) -> list[tuple[str, str]]:
    """The hreflang set every language version of a page carries, and the sitemap repeats."""
    langs = [(c, HOME + url_path(c, page)) for c in ("en", *STRINGS_FILE)]
    return [*langs, ("x-default", HOME + url_path("en", page))]


def _between(start: str, end: str, repl: str, text: str) -> str:
    return _sub_once(re.escape(start) + r"(?s:.*?)" + re.escape(end), repl, text)


def sub_page(page: str, index_html: str) -> str:
    """index.html with the sub page's body and script, before build() gives it a language and a URL."""
    spec = SUB_PAGES[page]
    out = _sub_once(r'<html lang="en">', f'<html lang="en" data-page="{page}">', index_html)
    # the header keeps what works on any page: title, language, light/dark, share
    for tag, id_ in (
        ("span", "freshness-pill"),
        ("button", "refresh-btn"),
        ("button", "pwa-help-btn"),
    ):
        out = _sub_once(rf'\n *<{tag} class="{id_}"[^>]*>[^<]*</{tag}>', "", out)
    out = _between("    <!-- PULL-TO-REFRESH", "    <!-- Share toast", "    <!-- Share toast", out)
    nav = re.search(r'\n    <nav class="bottom-nav"(?s:.*?)\n    </nav>\n', out)
    if nav is None:
        raise ValueError("index.html: the section bar was not found")
    out = _between(
        "    <!-- The files the main text needs", "</script>\n", "", out
    )  # the gold page's own
    body = spec["body"] + (nav.group(0) if spec.get("nav") else "")
    out = _between("    <!-- First-glance orientation strip", "\n    </nav>\n", body, out)
    if not spec.get("chart"):
        out = _between("    <!-- `async` like Sentry above", "</script>\n", "", out)  # Chart.js
    out = _sub_once(r' data-metal="gold" aria-current="page"', ' data-metal="gold"', out)
    if "metal" in spec:
        tag = f' data-metal="{spec["metal"]}"'
        out = _sub_once(tag, f'{tag} aria-current="page"', out)
    if "ink" in spec:
        dark, light = spec["ink"]
        out = _sub_once(
            'name="theme-color" content="#1A1612"', f'name="theme-color" content="{dark}"', out
        )
        out = _sub_once("#FBF7EE", light, out)
    if "image" in spec:
        out, n = re.subn(r"gold-rate-tracker/og\.png", f"gold-rate-tracker/{spec['image']}", out)
        if n != 2:
            raise ValueError(f"index.html: expected two share images, found {n}")
    out = _sub_once(r'<script src="app\.js', f'<script src="{spec["script"]}', out)
    return _sub_once(
        r"    <!-- The same page in Hindi(?s:.*?)-->\n(?:    <link rel=\"alternate\"[^\n]*\n)+",
        "".join(
            f'    <link rel="alternate" hreflang="{c}" href="{u}" />\n' for c, u in alternates(page)
        ),
        out,
    )


def build(code: str, index_html: str, strings: str, page: str = "") -> str:
    said = page_strings(code, strings, page)
    title, desc = html.escape(said["pageTitle"]), html.escape(said["pageDescription"])
    path = url_path(code, page)
    url = f"{HOME}{path}"
    out = sub_page(page, index_html) if page else index_html
    if code != "en":
        out = _sub_once(r'<html lang="en"', f'<html lang="{code}" data-forced-lang="{code}"', out)
        out = fill_text(code, strings, out)
        # the language list names the page's own language before (or without) the scripts
        out = _sub_once(rf'<option value="{code}"', f'<option value="{code}" selected', out)
    out = _between("    <!-- The site's name for search", "</script>\n\n", "", out)
    out = _sub_once(
        r'<meta charset="utf-8" />',
        '<meta charset="utf-8" />\n'
        "    <!-- Generated by scripts/build_hi_page.py from index.html: do not edit by hand. -->\n"
        f'    <base href="{"../" * path.count("/")}" />',
        out,
    )
    out = _sub_once(r"<title>[^<]*</title>", f"<title>{title}</title>", out)
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        out = _sub_once(
            rf'<meta {attr} content="[^"]*" />', f'<meta {attr} content="{desc}" />', out
        )
    for attr in ('property="og:title"', 'name="twitter:title"'):
        out = _sub_once(
            rf'<meta {attr} content="[^"]*" />', f'<meta {attr} content="{title}" />', out
        )
    out = _sub_once(
        rf'<meta property="og:url" content="{re.escape(HOME)}" />',
        f'<meta property="og:url" content="{url}" />',
        out,
    )
    out = _sub_once(
        rf'<link rel="canonical" href="{re.escape(HOME)}" />',
        f'<link rel="canonical" href="{url}" />',
        out,
    )
    out = re.sub(
        r'href="[^"]*" data-lang-href="([^"]*)"',
        lambda m: f'href="{url_path(code, "") + m.group(1) or "./"}" data-lang-href="{m.group(1)}"',
        out,
    )
    # <base> would send a bare "#..." to the English gold page, for a tap before the scripts have run
    return re.sub(r'(<a [^>]*href=")(#)', rf"\g<1>{path}\2", out)


def expected(code: str, page: str = "") -> str:
    return build(
        code,
        SRC.read_text(encoding="utf-8"),
        (ROOT / STRINGS_FILE.get(code, "i18n.js")).read_text(encoding="utf-8"),
        page,
    )


def sitemap() -> str:
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!-- Written by scripts/build_hi_page.py. Indexable pages only (how-we-know.html is noindex). Submitted in",
        "     Google Search Console by GG (docs/FOR_GG.md). No lastmod: the home page changes every few hours, and a",
        "     stale lastmod is worse than none. The language URLs name each other (hreflang), as the pages do. -->",
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ]
    for page in ("", *SUB_PAGES):
        for code in ("en", *STRINGS_FILE):
            out += ["  <url>", f"    <loc>{HOME}{url_path(code, page)}</loc>"]
            out += [
                f'    <xhtml:link rel="alternate" hreflang="{c}" href="{u}" />'
                for c, u in alternates(page)
            ]
            out.append("  </url>")
    return "\n".join([*out, "</urlset>"]) + "\n"


def outputs() -> dict[str, str]:
    """Every file this script owns, by its path from the repo root."""
    pages = [("", c) for c in STRINGS_FILE]
    pages += [(p, c) for p in SUB_PAGES for c in ("en", *STRINGS_FILE)]
    return {f"{url_path(c, p)}index.html": expected(c, p) for p, c in pages} | {
        "sitemap.xml": sitemap()
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    stale = 0
    for name, want in outputs().items():
        out = ROOT / name
        if args.check:
            ok = out.exists() and out.read_text(encoding="utf-8") == want
            stale += not ok
            print(
                f"{name} is up to date"
                if ok
                else f"{name} is stale: run python scripts/build_hi_page.py"
            )
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(want, encoding="utf-8", newline="")
        print(f"wrote {name}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
