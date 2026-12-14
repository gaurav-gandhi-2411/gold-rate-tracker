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
| width list | the same band evaluated at the three slots, that day | the mockup uses the ADR 081 backtest means (R4: 211, 117, 86 Rs per 10,000 Rs/g at 13.25, 5, 3 h to the fix; run 49162493861) on a SAMPLE price of 10,000 |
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
- No design-reviewer sign-off: required before a T2 UI wave closes (this is the design, not the wave).
- Hindi not reviewed by a Hindi reader.
- The width list uses backtest means; real days will vary, so the real list should be that day's computed widths.
