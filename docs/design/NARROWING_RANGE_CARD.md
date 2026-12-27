# Narrowing-range card: design (flag OFF, nothing live)

Brief of 2026-12-14, item 4. **Status (2026-12-20): built behind flag `narrowing_range`, which stays OFF; see "Build" at the end of this file.** The paragraph below is the 2026-12-14 design status, kept as written ("design and static mockup only. Nothing in `app.js`, `i18n.js`, `forecast.json` or the service worker changes; no flag exists yet"); the mockup and screenshots it names live on the design branch (`docs/narrowing-range-card-design`), not here. GG decides when to build it, and only after the ADR 082 promotion rules pass (bands: coverage in [0.72, 0.88], Wilson containing 0.80, mean width at most 1.10x current, better Winkler, at least 15 paired forward days; P4 against P3 by rule v7, at least 20 real days).

## What the user sees

One card under the existing estimate: "Where the next official rate may land", a time line "Updated 22:15 · the range narrows as the official rate approaches", the range in rupees per gram, a bar whose filled part shrinks, and a three-row list of the widths at the three update times (22:15, 06:30, 10:30 UTC-slots shown in the visitor's own clock in the real build), the current one marked. A note says why it narrows and what a past-days test showed, and that it is an estimate, not a promise.

Mockup: `docs/design/narrowing_range_card.html` (open it in a browser; buttons switch language, slot and state). Screenshots, 480 px wide: `reports/screenshots/adr082-design/` (`en_night`, `en_close`, `en_loading`, `en_empty`, `en_error`, `hi_night`, `hi_close`).

## Where each number comes from (computed, never typed)

| On the card | Source | Today |
|---|---|---|
| range low and high | the promoted band's half-width around the promoted centre, from `forecast.json` | does not exist: the live range is a fixed width (Rs 259 per 10,000 Rs/g at every time), so today the card would be false |
| "Updated HH:MM" | the issue time of the entry the range was computed at | to be added with the field |
| width list | the same band evaluated at the three slots, that day | the mockup uses the ADR 081 backtest means by hours-to-the-fix BUCKET (R4: 211 for (10,14] h, 117 for (3,6] h, 86 for [1,3] h, Rs per 10,000 Rs/g; run 49162493861, `tables.*.R4.mean_width_rs_per_10k`) on a SAMPLE price of 10,000. The [1,3] h bucket pools the 08:30 (3 h) and 10:30 (1 h) slots, so its row is labelled "08:30-10:30"; the real card shows that day's own width at each slot |
| "about 8 days in 10" | the forward coverage once measured; until then the backtest figure, worded "in a test on past days" | R4 pooled coverage 79.5% (run 49213612329), PM-target subset 82.8% (run 49213971194): the wording must be replaced by the measured live record (as `reliabilityCoverageLive` already does) as soon as there are 30 live days |

The page must hide the card, not guess, when any input is missing or older than 3 hours.

## Honest-wording rules

- The card says "estimated range" and "estimate, not a promise"; it never says "guaranteed", "accurate" or "forecast to land at".
- "Narrows" is stated only because the promoted band is hours-aware by construction; if the promoted band were not (the current one is not), the card must not ship.
- Hindi follows `docs/HINDI_GLOSSARY.md`: रेंज (not दायरा), अनुमान/अनुमानित, आधिकारिक भाव. Wording to be checked by a Hindi reader before launch (`docs/HINDI_CONTESTED.md` process); not done.
- Times: the real build shows slots in the visitor's local time with the zone named; the mockup shows UTC-slot labels only because it is static.

## States (rule 15a)

| State | Shown when | Where to see it |
|---|---|---|
| loading | forecast file not yet fetched | `en_loading.png`, mockup button "Loading" (skeleton respects `prefers-reduced-motion`) |
| empty | no fresh entry (world price stale, or before the first slot of the day) | `en_empty.png` |
| error | fetch failed | `en_error.png` (`role="alert"`, says the price above is unaffected) |

Accessibility: buttons and list are plain semantic elements, focus ring visible, the bar has an `aria-label` carrying the same numbers as the text, the width list uses `aria-current="step"` for the current row, the card is an `aria-live="polite"` region so a slot change is announced once.

## Tokens

The mockup uses only `style.css` custom properties (`--surface`, `--line`, `--cream*`, `--gold`, `--gold-glow`, `--display`); no new colours or fonts. Header, logo and favicon are unchanged because this is a card in the existing page.

## Not done, and why

- No build in `app.js` / `i18n.js` and no flag: the data field does not exist, and building the UI before the band is promoted would add dead code to a page whose service-worker version, CRLF line endings and tests are shared with live features.
- Design-reviewer verdict recorded below (sign off with conditions, six conditions open). It signs off the direction, not a build or the wave.
- Hindi has had the LLM-consensus check below (label: "LLM consensus", as in `docs/HINDI_GLOSSARY.md`), including a second blind round across different model families; contested strings are listed in `docs/HINDI_CONTESTED.md`. Nothing is waiting on a person for the Hindi.
- The width list uses backtest means; real days will vary, so the real list should be that day's computed widths.

## Review log, 2026-12-14 (authoring session; not a sign-off)

Self design review, found and fixed in this revision:

1. **Label/number mismatch.** The third width row read "10:30 ... about Rs 86 wide", but 86 is the mean of the whole [1,3] h bucket (it pools the 08:30 and 10:30 slots), and 10:30 is 1 h before the fix. Now labelled "08:30-10:30".
2. **Bare UTC times.** Rows and the "Updated" line showed 22:15 / 06:30 / 10:30 with no zone, which a reader takes as local (10:30 UTC is 16:00 IST). The mockup now says UTC and says the real card shows local time.
3. **Unlabelled bar.** The "lower / higher" end labels implied a price axis the bar did not have. The ends now show the rupee ends of the widest (22:15) range, with a one-line caption saying the filled part is the current range.
4. **Not fixed, flagged.** The card shows the PM-target slots only (fix at 11:30 UTC). On an AM-target day the slots and widths differ (1, 3.5, 5.5 h bucket mapping), so the real build needs both layouts or a single hours-to-fix layout. Small-text contrast of the note lines on the dark surface was not measured.

Hindi, blind check, round 1 (LLM consensus; one model family only, so it does not count as the consensus, see round 2): three models (Sonnet, Opus, Haiku) translated the ten English strings from the glossary rules alone, without seeing the existing Hindi. All three agreed with the existing wording on the title, "कम/ज़्यादा", the loading string and the empty/error structure, and on "10 में से 8 दिन". All three differed from the old Hindi in three places, now changed: "सिकुड़ती है" became "छोटी होती जाती है"; the elliptical first note sentence became a full "जितना ... उतना" clause; "नमूना आँकड़े" became "नमूने के आँकड़े". Left as is and flagged for a human reader: "चौड़ी" for "wide" (one model proposed "की रेंज"), "वादा नहीं" versus "पक्का वादा नहीं", and the gender of रेंज (3 of 4 versions, including ours, use feminine).

Hindi, blind check, round 2 (LLM consensus, 2026-12-14): four different families scored the ten mockup strings plus two new how-we-know strings (ADR 083), blind to who wrote them, on the four criteria of `scripts/hindi_audit_judge.py` (natural, correct, glossary, grammar; 1-5, pass at 4). Judges: llama3.1:8b (Meta), qwen2.5:14b (Alibaba), gemma3:4b (Google), and Claude (one blind subagent). Each local judge was calibrated first on the script's constructed cases (32 expected pass or fail cells) and kept at 0.90 accuracy or better (llama 0.906, qwen2.5:14b 0.938, gemma3:4b 0.906); qwen3:8b scored 0.844 and was dropped. gemma2:9b and qwen3:30b-a3b, used in the October audit, are no longer installed, so gemma3:4b stands in for Google. Result (12 strings x 4 criteria = 48 cells x 4 judges): all four judges pass 40 of 48 cells; pass rates llama 100%, gemma3 100%, qwen2.5:14b 96%, Claude 88%. Pairwise kappa is about 0 (-0.07 to 0.00) except llama vs gemma3 (1.00): it is NOT evidence of agreement, because almost every cell passes, so chance agreement is already near 1 (raw agreement 0.83 to 1.00). The local judges are lenient; Claude was the strict one and every flag below except two is Claude's. Changes made from it: "की रेंज" for "wide" in the width rows (two rounds now point away from "चौड़ी"), and "शुरुआती" for "earliest" in the bar caption. Still contested, listed in `docs/HINDI_CONTESTED.md`: the note (stiff "हिलने का समय", "टेस्ट"), the sample line, and the two ADR 083 strings. Evidence: `reports/hindi_audit_2026-12-narrowing/` (items, judgments, calibration).

## Design review, 2026-12-14 (design-reviewer agent, run by the authoring session)

Verdict: **SIGN OFF WITH CONDITIONS.** It signs off the design direction for a later build, not shipping. It rested on the static mockup and screenshots; the reviewer did not open the mockup in a browser or check light theme, 360 px, or native Hindi.

Measured by the reviewer from `style.css` hex values: note text (cream-mute) on the card surface 5.35:1 (passes AA); the same text on the highlighted row 3.93:1 (fails for small text, so the real card must not put muted text on the highlight); cream 14.2:1; gold 6.99:1; the bar track against the surface 1.08:1 (decorative, the gold end ticks carry the shape).

Fixed in the mockup now: the font token (`--sans`, not the non-existent `--body`), and the garbled `aria-label` on the width list.

Conditions to close before a build (all open; none blocks this design PR):

1. Bar geometry when the centre moves between slots or a later range is not inside the earliest one (the mockup is a symmetric toy case). Options: an absolute rupee axis anchored to the current official price, or a stated clamp.
2. AM-target days: a different slot list and hours-to-fix buckets; specify two layouts or one hours-to-fix layout (the mockup is false on half the days until then).
3. Live-region scope: announce only the range line, not the whole card; the error state needs a retry control; the loading skeleton must not announce its text twice; the empty state should say when the next estimate is due, and avoid "world price".
4. Verify at 360 px in English and Hindi (the screenshots are 480 px), with a realistic price (about Rs 14,000, wider than the sample).
5. Map spacing and radii to `--space-*` / `--radius-*` (colours already use tokens); raise the Hindi note to at least 14 px or use cream-dim.
6. Replace the "about 8 days in 10" wording with the measured live record once 30 live days exist; do not ship the backtest wording as a constant.

Should-fix, lower priority: show earlier ranges as ghost brackets so the narrowing is visible within one state; split "Updated" from the narrowing claim (it is in the dimmest line); a "SAMPLE" badge at the top of the mockup; specify the day wrap when UTC converts to local (22:15 UTC is 03:45 IST next day); `aria-current="step"` on list items is questionable.

## Build (2026-12-20, branch `feat/narrowing-range-card`): flag `narrowing_range`, OFF

What exists: flag `narrowing_range: false` in `flags.js` (turned on only when an ADR 082 band passes its promotion rule; GG pre-approved turning it on then; a SW `VERSION` bump goes with the flip); the card in `app.js` (`NARROWING-RANGE CARD` section); strings in `i18n.js` (`nr*` keys, EN and HI); styles at the end of `style.css`; tests (below). No file under `data/` changed.

**Producer (2026-12-20, `ml/narrowing_block.py`, behind the same flag).** `ml/inference.py` passes the forecast through `attach_narrowing` just before writing `forecast.json`. The block is added only when BOTH hold: `flags.js` has `narrowing_range: true` (the producer reads the same flag as the page), and `data/narrowing_source.json` exists. Today neither holds, so `forecast.json` is byte-identical (pinned by `tests/test_narrowing_block.py`). The builder:
- computes `hours_to_fix` from the times, rounds prices to whole rupees, and computes `live_record` from the live days (`k` counts a fix on either end as inside);
- validates the block with a Python copy of `narrowingValidate`, whose constants are pinned against `app.js`;
- has a test that runs the REAL `app.js` validator under node on the built blocks (`tests/helpers/narrowing_validate_cli.js`);
- never writes an invalid block.

Units: IBJA's 916 (22K) rate in rupees per gram, the unit of `next_fix.base_ibja`. Not the shop price.

**Update (2026-12-27): the missing link exists.** `python -m ml.adr082_live`, a step of `check-price.yml` right after the shadow writer, adds the block straight to `forecast.json` (`publish_card`), so no file with raw rates is written. It does nothing until `PROMOTED_BAND` and `PROMOTED_BAND_ON` are set. P4's value is never written, but the range is
symmetric around it, so `sqrt(low x high)` gives it back to within about a rupee. The paragraph below is the earlier state.

**What is still missing, on purpose: the writer of `data/narrowing_source.json`.** It needs the promoted band's value at each slot. The ADR 082 effect guard (`tests/test_adr082_effect_guard.py`) forbids any module except the shadow writer from reading the shadow before its look. So that writer belongs to the band promotion PR (brief A2), which changes the guard by GG's decision; that PR also flips the flag and bumps the SW `VERSION`.

That writer must also pick which fix the card shows: the nearest unpublished one. The page hides a block whose last slot is over 3 h old, and the gap between slots for the PM fix is up to 8 h 15 (22:15 to 06:30). So outside the AM fix's slots, the card can be empty or absent for hours.

### Data contract: `forecast.json` -> `narrowing`

```json
{
  "issued_at": "2026-12-20T04:30:00Z",
  "target_kind": "am",
  "target_fix_at": "2026-12-20T06:00:00Z",
  "band": "R4c",
  "unit": "rs_per_g_22k",
  "slots": [
    { "issue_at": "2026-12-19T22:15:00Z", "hours_to_fix": 7.75, "lo": 13852, "hi": 14148, "centre": 14000 },
    { "issue_at": "2026-12-20T04:30:00Z", "hours_to_fix": 1.5,  "lo": 14000, "hi": 14120, "centre": 14060 }
  ],
  "next_issue_at": null,
  "live_record": { "n": 23, "k": 18 }
}
```

| Field | Type and rule | Read by |
|---|---|---|
| `issued_at` | ISO 8601 with `Z` or an offset; not older than 3 h, not more than 5 min in the future | staleness gate, "Updated" line |
| `target_kind` | `"am"` or `"pm"` | validation only (one layout serves both) |
| `target_fix_at` | ISO; after `issued_at`, at most 48 h later | "official rate at HH:MM" line |
| `band` | `"E3c"` or `"R4c"` | validation only; never shown to visitors |
| `unit` | exactly `"rs_per_g_22k"` | validation (anything else is refused) |
| `slots` | array, at most 12, ascending `issue_at`; the LAST is current and its `issue_at` equals `issued_at`; `[]` = nothing issued yet (the empty state) | rows and axis |
| `slots[].issue_at` | ISO, not after `target_fix_at` | row label (local time) |
| `slots[].hours_to_fix` | number 0..48; equals (fix - issue) within 0.25 h | "N h before the official rate" |
| `slots[].lo`, `hi`, `centre` | finite numbers; `0 < lo < hi < 1e6`; `lo <= centre <= hi` | bars, range text, axis |
| `next_issue_at` | optional ISO or `null`; after `issued_at` | empty state only |
| `live_record` | `null` or `{n, k}` integers, `0 <= k <= n`; the key must be present | coverage line when `n >= 10` |

Any invalid value, a missing block, a block older than 3 h, or `forecast.json` itself lacking the block: **no DOM at all**. States: loading while `forecast.json` is in flight; error when the fetch failed (Retry re-fetches); empty when the block is valid but `slots` is `[]` (this is the reading of "empty" chosen here: a stale or invalid block must render nothing, so empty can only be "valid, nothing issued yet"); data otherwise. The card also removes itself when its data turns 3 h old while the tab stays open.

### The six design-review conditions

| # | How it is met | Where |
|---|---|---|
| 1 | One rupee axis per card from `min(lo)` to `max(hi)` over all slots; each slot's bar is placed at its true position on it, a tick marks its centre, the current slot is a filled gold bar in a highlighted row, earlier slots are unfilled ghost brackets; axis end labels are the two rupee values. | `app.js` `narrowingLayout`, `narrowingBuildParts`; `style.css` `.nr-track/.nr-bar/.nr-tick/.nr-axis` |
| 2 | One hours-to-fix layout for AM and PM days: each row is the slot's issue time in the visitor's own zone (`Intl`, zone named, weekday added only when that local day differs from today) and "N h before the official rate". No 22:15/06:30/10:30 anywhere; the fix time is also local. | `app.js` `narrowingTimeLabel`, `nrRowHours` |
| 3 | `aria-live="polite"` only on `.nr-range-line` (lead plus range); updated in place on a slot or language change so it is announced once. Loading: skeleton `aria-hidden`, no label, no `role=status`, `aria-busy` on the card, the sentence appears once. Error: `role="alert"`, "The price above is unaffected", Retry button (visible `:focus-visible` ring) that re-fetches `forecast.json`. Empty: next estimate time in local time if `next_issue_at` is known, else a neutral sentence; never "world price". Highlighted row uses cream text, never muted. | `app.js` `narrowingAssemble`, `narrowingBuildParts`, `narrowingRetry`, `renderNarrowingCard`; `style.css` `.nr-row--current`, `.nr-retry:focus-visible` |
| 4 | Verified in headless Chromium at 360 px, EN and HI, with the five-digit fixture (about Rs 14,000/g): page `scrollWidth == clientWidth`, no sideways scroll, and no element inside the card wider than the card or scrolling internally. Rows wrap (`flex-wrap`), text uses `overflow-wrap: anywhere`. | `tests/test_narrowing_range_headless.js` |
| 5 | Tokens only (`--space-*`, `--radius-*`, `--ts-*`, `--lh-*`, colour and font vars). Literals left: 1px and 2px borders (no border-width token exists in `style.css`), and `0.875rem` (14 px) for the Hindi note (no 14 px type token; `--ts-sm` is 13 px). Notes use `--cream-dim`, not `--cream-mute`. | `style.css` end of file |
| 6 | No backtest wording and no constant percentage. The coverage line renders only when `live_record.n >= 10`, from the measured counts: "In the last N live days the official rate landed inside the latest estimate's range k times." Wording is "estimated range" and "an estimate, not a promise"; tests refuse "guarantee", "accurate", "forecast to land", "past days", "backtest", "world price". | `app.js` `NARROWING_MIN_LIVE_DAYS`; `i18n.js` `nrNote`, `nrLiveRecord` |

Honesty choices beyond the six: the note says the range "tends to be narrower" closer to the fix (it does not assert that today's range is narrower); the "narrows" claim is not in the dim "Updated" line any more; the band id is never shown.

### Hindi (LLM consensus; no native review, by GG's decision of 2026-12-20; nothing here claims one)

**Round 3 (2026-12-20), the build's final strings.** All 14 `nr*` keys of `i18n.js`, judged blind with the rubric, glossary and calibration cases of `scripts/hindi_audit_judge.py`, unchanged. The order was shuffled with seed 42, and no judge was told who wrote a string.

Judges and calibration (32 expectation cells; a judge is kept at 0.90 or better):
- qwen2.5:14b (Alibaba) 0.938, kept;
- gemma3:4b (Google) 0.906, kept;
- llama3.1:8b (Meta) 0.844, dropped. It scored 0.906 on 12-14 with the same cases and settings, so a local judge's calibration is not stable from run to run.
- Claude (Anthropic; one blind subagent, which is not calibrated).

Results (VERIFIED, `reports/hindi_audit_2026-12-narrowing-build/summary_r3.json`):
- Every kept judge passes 9 of 14 strings.
- 5 strings are contested, each by one judge:
  - `nrLead`: Claude, natural 3, grammar 3. It reads "के भारत के" as awkward, and says "दिखाए" should be "दिखे" or "दिखाए गए".
  - `nrUpdated`: qwen. Its own suggestion, "जारी दिया गया", is ungrammatical; the usual form is "जारी किया गया".
  - `nrEmpty`, `nrError` and `nrRowsAria`: qwen, natural 3, with no alternative given.
- Pass rates: qwen 50 of 56 cells, gemma 56 of 56, Claude 54 of 56. llama (dropped) 56 of 56.

The contested list is in `docs/HINDI_CONTESTED.md`. Proposed for the flag-flip PR, which bumps the SW `VERSION` anyway: Claude's `nrLead` alternative, "{fix} पर भारत के आधिकारिक 22 कैरेट भाव की अनुमानित रेंज, प्रति ग्राम (ऊपर दिखे दुकान के भाव की नहीं)।", re-judged blind before it ships. No string was changed in this PR.

Reused from the 2026-12-14 blind rounds ("LLM consensus"): `nrTitle`, `nrUpdated` (mockup form), `nrLead` (mockup form), `nrLoading`, `nrError` (first two sentences), the first sentence of `nrNote` and "यह एक अनुमान है, वादा नहीं।".

New or changed in this build, to be listed with the contested strings (`docs/HINDI_CONTESTED.md`, on the design branch) when that file is next updated:

| Key | Hindi | Note |
|---|---|---|
| `nrRowHours` | आधिकारिक भाव से N घंटे पहले | new; "N h before the official rate" |
| `nrLatest` | ताज़ा | new; badge on the current row |
| `nrNote` | ...इसलिए रेंज आम तौर पर छोटी होती है। यह एक अनुमान है, वादा नहीं। | "आम तौर पर" is new (mockup said "रेंज छोटी होती है"); the backtest sentence is dropped |
| `nrLiveRecord` | पिछले N लाइव दिनों में आधिकारिक भाव k बार रेंज के अंदर रहा। | new; "लाइव दिनों" is the likeliest to be contested (alternatives: "असली दिनों") |
| `nrRetry` | फिर कोशिश करें | mockup had "कुछ मिनट बाद फिर कोशिश करें" |
| `nrEmpty`, `nrEmptyNext`, `nrEmptyNeutral` | अगले आधिकारिक भाव का अनुमान अभी नहीं है। / अगला अनुमान HH:MM के आसपास आएगा। / अगला अनुमान तैयार होते ही यहाँ दिखेगा। | new; mockup's empty sentence minus "दुनिया का भाव" |
| `nrRowsAria` | अपडेट के समय के हिसाब से अनुमानित रेंज | mockup said "रेंज की चौड़ाई" |
| `nrUpdated` | अनुमान HH:MM पर जारी | changed 2026-12-20 (design review: issue time, not a refresh time) |
| `nrLead` | ... के भारत के 22 कैरेट आधिकारिक भाव की अनुमानित रेंज, प्रति ग्राम (ऊपर दिखाए दुकान के भाव की नहीं)। | changed 2026-12-20; the clause reuses the live `cmpBasisEstimate` wording |
| `nrLiveRecord` | ... आख़िरी अनुमान की रेंज के अंदर रहा। | changed 2026-12-20 (says which range is counted) |

### Design review of the build, 2026-12-20 (design-reviewer agent)

Verdict: **SIGN OFF WITH CONDITIONS.** All six conditions of 2026-12-14 PASS on the build, judged from 8 real-browser screenshots (`reports/screenshots/narrowing-card/`) and the code. Its should-fix copy items, done in this PR because the flag may turn on automatically at promotion:

1. The card sits beside the shop price but never said it is not that price, nor 22K. The lead now reads "Estimated range for India's official 22K rate at HH:MM, per gram (not the shop price at the top)." In EN, with the matching clause in HI.
2. "Updated HH:MM" read as a page refresh time. It now reads "Estimate issued HH:MM".
3. "landed inside the range" did not say which range. It now reads "the latest estimate's range": the producer must count the range of the last slot before each fix, and the contract says so.
4. Still open, a gate before the flag turns on: the new Hindi strings are LLM consensus only, with no native review.

Nits left open: the axis end labels sit under the highlighted row; the "Latest" badge is 11 px (`--ts-xs`).

The `live_record` counts are defined as: n = live days with a published fix and a card shown, k = days the fix landed inside the range of the latest slot shown before it.

### Tests

`tests/test_narrowing_range.js` (pure logic, `node --test`, in the required `pwa-js` job), `tests/test_narrowing_range_headless.js` (real page, Playwright; `pwa-headless` job, NON-blocking per GG 2026-10-30 until 5 clean real runs over 24 h, pinned by `tests/test_narrowing_range_wiring.py`), plus new cases in `tests/test_feature_flags.js` (flag pinned false) and `tests/test_feature_flags_headless.js` (flag off with a valid block served: DOM element count equals the baseline load; a variant with the flag hardcoded true shows the card). Fixture: `tests/fixtures/forecast_narrowing.json`, rebased in time by `tests/helpers/narrowing_fixture.js`.

### Local preview (for screenshots; changes nothing in the repo)

The flag is honoured from `?ff=` on `127.0.0.1`/`localhost` only. The page needs a `forecast.json` with a fresh block (issued less than 3 h ago), so serve a scratch copy of the repo, not the repo itself:

1. `python scripts/preview_narrowing_card.py --out <new empty dir outside the repo>/site` (add `--state empty` or `--state stale` for those cases; default `data`). It copies the served files, adds the fixture block with times shifted so `issued_at` is 5 minutes old, and refuses an `--out` inside the repo. The block expires after 3 h: re-run into a new directory to refresh it. Tested by `tests/test_preview_narrowing_card.py`.
2. From that `site` directory: `python -m http.server 8765 --bind 127.0.0.1` (note the PID; stop only that PID).
3. Open `http://127.0.0.1:8765/?ff=narrowing_range`. Hindi: use the `हिं` toggle, or set `localStorage.lang = "hi"`. 360 px: browser devtools device mode. Error state: rename `data/forecast.json` in the scratch copy, reload, then restore it and press Try again. Loading: throttle the network in devtools.
