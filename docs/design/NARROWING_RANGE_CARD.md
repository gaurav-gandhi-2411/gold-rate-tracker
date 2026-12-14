# Narrowing-range card: design (flag OFF, nothing live)

Brief of 2026-12-14, item 4. **Status: design and static mockup only.** Nothing in `app.js`, `i18n.js`, `forecast.json` or the service worker changes; no flag exists yet. GG decides when to build it, and only after the ADR 082 promotion rules pass (bands: coverage in [0.72, 0.88], Wilson containing 0.80, mean width at most 1.10x current, better Winkler, at least 15 paired forward days; P4 against P3 by rule v7, at least 20 real days).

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
