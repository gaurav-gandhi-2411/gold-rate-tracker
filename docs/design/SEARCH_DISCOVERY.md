# Search discovery: audit and design (brief item 3, 2026-12-20)

Status: DESIGN for GG. Nothing here is built. Items 3a (Search Console) and 3b (basics) can ship without
GG's accounts, except the verification tag. Item 3c (pages people search for) is reported before
anything is built, as the brief asks.

Why: about 34 visitors a week, flat over 9 weeks, and no referring site at 3 or more in any week
(B0 report, workflow run 50578249405). Nobody finds the site by searching today, or at least nothing
shows that anyone does. Search Console will say which.

## 1. What the site serves today (VERIFIED 2026-12-20, master `6ff5d291`)

| Check | Result |
|---|---|
| Served HTML pages | `index.html` (indexable); `how-we-know.html` (`noindex` since #1962); `og.html` excluded from the build |
| `<title>` (index) | "Gold Rate Today · Is it a good price?" |
| `meta description` (index) | "22K gold rate — closely matched to real shop prices, compared with Tanishq's listed rate when reachable. ..." |
| `link rel=canonical` | absent |
| `hreflang` | absent |
| Structured data (JSON-LD) | absent |
| `sitemap.xml` | 404 at `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/sitemap.xml` |
| `robots.txt` | 404 at the host root. It can only live in a repo named `gaurav-gandhi-2411.github.io`, and it is not needed: nothing is blocked |
| Rate in the static HTML | no: `<h1 id="hero-price" hidden>—</h1>`. `app.js` fills it from `data/*.json`; rendered, the `h1` reads e.g. "₹11,735" |
| Hindi | **no URL of its own.** The language is chosen in the browser (localStorage, then `navigator.languages`). Googlebot sends no Hindi preference, so Google only ever sees English |
| Lighthouse (mobile, **snapshot** mode, local copy with Global Privacy Control on so no visit was counted) | SEO 100, Accessibility 100, Best Practices 100; 36 passed, 0 failed |

The Lighthouse snapshot mode runs only part of the SEO audits. Performance was not measured: a
local server says nothing about real load time. A performance trace of the live site is still to do.

## 2. Basics: small fixes, one PR, no visible change (3b)

1. `<link rel="canonical" href="https://gaurav-gandhi-2411.github.io/gold-rate-tracker/">` on `index.html`.
   This merges `index.html`, `?ff=...` and other variants into one URL.
2. `sitemap.xml` listing the indexable URL(s) with `lastmod`. The data workflow does not need to touch
   it; Google re-crawls a daily-changing home page on its own.
3. A truthful description, still under 160 characters. The current one leads with Tanishq, which is
   reachable only some of the time. Proposed: "Today's 22K and 24K gold rate in India from IBJA's
   official fix, how it compares with recent weeks, and the likely range of the next fix." The words
   still go through the existing jargon check.
4. Structured data: **none proposed.**
   - Google shows no rich result for a commodity price; `Product`/`Offer` would claim the site sells gold, which is false.
   - `Dataset` fits the history file, but it is not what a person searching wants.
   - `WebSite` alone gives no rich result. Adding markup that brings nothing is not worth the review.
5. hreflang: only after a Hindi URL exists (section 3). Pointing hreflang at a page whose language
   depends on the browser would tell Google something untrue.

## 3. Pages people search for (3c): DESIGN, report before building

Searches named in the brief: "gold rate today", "22 carat gold rate today", "aaj ka sone ka bhav",
and city variants. CC has no search-volume data; Search Console will supply it after verification.
Until then, the order below is judgement (INFERRED), not measured.

### 3.1 A Hindi URL (`/hi/`): highest value, smallest risk

- A static `hi/index.html` that boots the same app with Hindi forced (`lang="hi"` in the HTML, Hindi
  `<title>` and description).
  - Example title: "आज का सोने का भाव (22 कैरेट) · क्या यह अच्छा भाव है?". All Hindi strings go through the blind
    multi-family LLM check, like the narrowing card's.
- Reciprocal `hreflang="en"` / `hreflang="hi"` / `x-default` on both pages, and canonical to itself on each.
- The language switch on `/hi/` moves to `/` and back. A stored preference still applies on the root
  page only, so nobody who chose Hindi sees English on return.
- Cost: one HTML file, a few lines in `app.js`/`i18n.js` to honour a forced language, tests, and a
  service-worker precache entry.

**As built (2026-12-20, PR "the Hindi URL"):**
- `hi/index.html` is generated from `index.html` by `scripts/build_hi_page.py`, and a test fails if it is stale.
  - It carries `<base href="../">`, so it serves from the same files and fetches the same data.
  - Its title and description are the already-audited Hindi `pageTitle` / `pageDescription` from `i18n.js`. So no new Hindi string was introduced, and no new blind check was needed.
  - The example title above was not used: the audited strings were kept.
- **Change from the design: the switch does not navigate.** It switches in place on both pages, as before.
  - Navigating between `/` and `/hi/` broke an existing accessibility contract: the language change is announced by the live region, updated in place (`tests/test_narrowing_range_headless.js`). It would also lose the reader's scroll position and inputs.
  - A visit to `/hi/` stores Hindi, so the root page and "How we know" follow it.
  - `/hi/` always opens in Hindi, whatever is stored.
- **Known limit:** the body's static text is still English in the HTML until `app.js` runs. Google renders JavaScript, so the indexed text should be Hindi.
  - Search Console's URL inspection of `/hi/` will show the rendered page.
  - If it shows English snippets, pre-rendering the body's static strings is the follow-up.

### 3.2 The rate in the HTML itself

Google renders JavaScript, but slowly and not always. The daily data job could write the latest IBJA
22K rate and its date into a static block in `index.html` (and `/hi/`), for example "22K: ₹11,735 per
gram (IBJA, 19 Dec 2026)". The app then replaces it as today. That makes the page's text match the
search before any script runs.
- Risk: a data job that writes HTML. It touches `check-price.yml` or its scripts, so it goes to GG.
- Recommended only if Search Console shows impressions with a poor click-through rate. Until then,
  park it.

### 3.3 City pages: recommend NOT now

- A city page would hold the same national rate as the home page, plus "shop prices vary by city and
  jeweller".
- Google treats a set of near-identical pages that differ only by city name as doorway pages and
  ranks them down, or drops the whole site.
- The site has no city data of its own. The only city-granular source, Kalyan, is in shadow (ADR 026),
  and the brief forbids inventing or copying city rates.
- If built later, each city page must carry something true and different. The only candidate is
  Kalyan's own listed city rate, once ADR 026 Phase D is approved, shown as "Kalyan's listed rate in
  <city>" with its time. Even then, each page states plainly that the rate shown is India's official
  IBJA rate and that shop prices vary by city and jeweller.
- Proposed order: **3.1 first, then 3.2 if the data supports it; city pages only after ADR 026 Phase D.**

## 4. Share card (3d): design summary

- **The card:** the existing daily OG image (`og.png`, refreshed by the bot) shows the rate. It needs to
  show four things only: the 22K rate per gram, the change since the previous fix, the date, and the
  site link. It carries no verdict or advice.
- **WhatsApp:** a one-tap "Share on WhatsApp" button opens
  `https://wa.me/?text=<encoded text>`, which needs no SDK and no account.
  - The text is the same four facts plus the page URL.
  - The button has its own label in both languages and its own focus style.
- **Measurement:** one cookieless analytics event `share-whatsapp` through the existing `analyticsSend`
  (path only, no personal data). DNT and Global Privacy Control are respected as today, so the count is
  a lower bound.
- **Live checks:** a verifier, a headed-browser check in EN and HI at 360, 390 and 1280 px, the
  banned-jargon check, and screenshots. GG pre-approved it to go live after these.
