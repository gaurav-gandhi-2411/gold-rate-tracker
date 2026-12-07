# Model status

Updated 2026-12-06. Computed from real forecast days only; the one exception is the labelled backtest section near the end. Rule: ADR 072 (frozen, hash `e4efabec2193`).

## What is live and how it is doing

Real days scored since 2026-10-07: **36** (latest 2026-12-03).

- Average miss on the next official rate: **Rs.147** per gram vs **Rs.152** if we had just repeated the last rate (-3.8%).
- Right about up or down on **67%** of 36 days the rate moved.
- The stated range held the actual rate on **67%** of 36 days (target 80%).

## What is being tested

| Challenger | Real days | Where it stands | Error vs live | Verdict |
|---|---|---|---|---|
| Earlier model (ridge + small neural nets), now running in the background | 36 | safe estimate of the gain -12.4% (needs more than +5%); 145 decision days left | -1.5% | not yet |
| Live model re-fitted on the last 60 days only | 36 | safe estimate of the gain -13.9% (needs more than +5%); 145 decision days left | +1.3% | not yet |
| Live model with its own Monday setting | 36 | safe estimate of the gain -4.2% (needs more than +5%); 145 decision days left | +1.6% | not yet |
| Hourly world-price model (2026-10-16 check: too early; a fresh check is fixed in ADR 076) | 0 | not started | n/a | not started |
| Live model averaged with the hourly model (joins after the hourly model does) | 0 | not started | n/a | not started |

A challenger replaces the live model only if we can be confident it beats it by more than 5% (the safe estimate in the table is the lower bound of its gain, adjusted for looking every day and for three challengers), keeps its range at target and is not worse on up/down. Nothing is judged before 20 real days. A challenger that has not qualified 180 decision days (days with an official rate) after its start date is retired, not promoted.

Pattern check, Earlier model (ridge + small neural nets), now running in the background (36 days): the daily differences repeat from one day to the next by -0.18 (1 day) to +0.15 (4 days).

Pattern check, Live model re-fitted on the last 60 days only (36 days): the daily differences repeat from one day to the next by -0.07 (1 day) to -0.26 (4 days).

Pattern check, Live model with its own Monday setting (36 days): the daily differences repeat from one day to the next by -0.10 (1 day) to +0.14 (4 days).

Range test W2 (ADR 074; background only, it never changes the live range): the live model's forecast with a range sized by how big the forecast move is. Real days: **21** since 2026-10-30. Its range is judged only after 40 real days, earliest 2026-12-30; nothing is read before that.

## Were the inputs on time?

- Jeweller price visits: **33 of 46** scheduled visits since the schedule began (2026-10-05) ran within 45 minutes of their time (13 did not). Of the 13 not run on time: 5 never dispatched (laptop off or scheduler idle), 8 ran late (within 6 hours, after the laptop came back). Inferred from GitHub run records only, which does not tell a laptop that was off from a scheduler that did not fire.
- Overnight model forecast: published on **4 of 4** nights, typically 237 minutes after the US gold close.
- Why those 16 visits were missed (from the laptop's own records, checked 2026-10-09): 4 were before the timed visits were set up on 2026-10-05; 11 happened while the laptop was shut down; 1 were requested on time but the run was cancelled before it finished. A laptop that is shut down cannot run a visit; the dispatcher also catches up once when the laptop is back, which records one late reading, not the missed ones.

## What the December 2026 backtests found (not live days; nothing here is live)

- **A better range exists, and its gain is small.** On 4,385 daily origins of world gold in rupees, a band sized with the GVZ gold-volatility index (E3) scores 2.0% better than the current band at about the same width (441 vs 445 Rs per 10,000 Rs/g; one-sided p 4.9e-11, passes all three range gates). It enters a forward shadow; it is not live and the live range is unchanged.
- **Forecasting the fix from the world price alone lost to doing nothing.** Over 147 days the average miss was Rs.163 per gram for the simple parity model (E1) and Rs.156 with calendar effects (E4), against Rs.113 for repeating the last rate and Rs.104 for the live model. Hourly updating (E2) also lost to repeating the last rate. None of the five point tests rejected.
- **The live hit rate is not explained by the world-price part.** The current band's rule covers 79.8% of backtest origins on world gold in rupees, against 67% on the 36 real days when this was written (2026-12-07), so the shortfall sits in what the world price does not capture (the Indian premium and fix noise). ADR 081 (registered, not yet scored) splits the two.
- Source: `docs/analysis/MODEL_EXPERIMENTS_2026-12.md`. These tests use about two years of hourly data for the point models and about 23 years of daily data for ranges, and they test the world-price component only.

## Dates

- 2026-10-16: hourly world-price check (ADR 066) ran once, as written: too early. Final; the next check is fixed in ADR 076 (first look 2026-11-16 or later).
- 2026-10-22: morning-rate vs last-reading decision for the weekend estimate (ADR 063).

## Anything that fired

- Automatic fallback has not triggered (last checked 2026-12-06).
- Live model changes: none.
