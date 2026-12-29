# ADR 089: one registered family of ideas for a better forecast

**Status:** registered 2026-12-29 (GG's overnight brief), before anything was scored. The rule is `ml/experiment_family_089.RULE`; its SHA-256 is at the foot of this page and is checked on every run.

Nothing a user sees changes with this ADR, and nothing here can change it: the best outcome is a forward shadow with its own registration.

## Context

- P4 (ADR 081) forecasts IBJA's next rate as the last rate moved by a fitted share of the world price move since. In its backtest it missed by Rs 50.3 a gram against Rs 84.8 for "no change". ADR 082 is testing it on days that had not happened yet.
- What is left of the miss is partly the world price moving after the forecast is made, which nobody can remove, and partly IBJA's own rate moving apart from the world price. These ideas aim at the second part.
- IBJA states that its panel is polled from 11:30 to 12:00 and from 16:30 to 17:00 IST and that the rate is shown a few minutes later. P4 measures the world price at 11:30 and 16:30, the last hourly price known at publication.

## Decision

1. **Data.** Everything is from before 2026-12-14. Targets up to 2026-06-26 are the *design* part; targets from 2026-07-01 are the *holdout*. The design run is given nothing from 2026-06-27 on: later rates and prices are cut off before anything is computed.
2. **Two stages, both on GitHub's runners.** The design run scores every grid entry and picks one per idea. That choice is committed as `reports/adr089/selection.json`. The holdout run then scores the picks once; the script refuses to run again when its result is committed. An idea that does not beat its baseline on the design part is dropped, and its tests stay in the family with p = 1.
3. **Nine ideas for the forecast:** the effective time of the fix; a pull toward the usual premium; a pass-through that depends on the size, sign and age of the move, on gaps and on volatility; a better rupee input; a weighted average of several forecasts; a separate treatment after weekends and holidays; a slope fitted on absolute errors; a gold price without futures roll jumps; and the useful pieces together.
4. **Two ideas for the range:** a conformal range that corrects its own level as it misses, and a quantile regression on hours and volatility.
5. **The tests.** One-sided Diebold-Mariano with the Harvey-Leybourne-Newbold correction, one value per target rate. 31 tests: 13 primary (nine ideas against P4, two ranges against E3c and against R4c) and 18 secondary (nine ideas against P3 and against "no change"). Benjamini-Hochberg at 5% is run over all 31 and over the 13 alone, and a winner must pass both. Without that second condition, easy wins over "no change" would lower the bar for the tests that matter.
6. **A winner** also has a lower error than P3 and "no change". For a range: coverage of 72% to 88%, 80% inside the Wilson interval, and a width of at most 1.10 times R4c's.
7. **What follows.** A winner gets a forward shadow, registered on its own and counting only from its merge. Nothing is promoted here.

## Sources and their terms

| Source | Use | Terms |
|---|---|---|
| IBJA rates | target | the project's own encrypted record, unchanged |
| Yahoo hourly prices (gold, silver, rupee, PAXG) and daily GVZ | inputs | the project's existing provider; only derived figures are published |
| ECB euro reference rates | a check on the rupee series only | free reuse with citation |
| FBIL reference rate | **dropped** | its terms could not be read (the page needs a browser), so its use is not established |
| RBI reference-rate archive | **dropped** | the site's terms prohibit caching |
| Dukascopy | **dropped** | the terms forbid automated collection without written consent |
| HistData | **dropped** | no licence stated |

So the "better rupee" idea can only reshape the Yahoo series. A true onshore rate was not tested.

## Consequences and limits

- **The holdout is new to this family, not to the project.** ADR 080 and 081 scored P4, E3 and R4 on data up to 2026-12-11, and R4c's two constants were fitted on it. That flatters the baselines, not the new ideas, so a pass is still meaningful; a narrow failure is less so.
- One period of about five and a half months decides. A calm or wild spell can favour one idea.
- IBJA's silver record is too short for two parts. Silver results are exploratory and can win nothing.
- Yahoo keeps 5-minute prices for 60 days, all inside the holdout. That scan runs with the holdout and selects nothing.
- The forward records of ADR 082, 085, 086, 087 and 088 are not read. A test checks that the script does not name them.

## Result (2026-12-29)

**No winner.** The holdout ran once (run 52572156477 at `fc42c6a4`; 791 forecasts, 210 rates). Three ideas had been dropped on the design part. Of the other six, five were Rs 0.2 to 0.9 a gram worse than P4, and PAXG in place of futures was Rs 0.85 better (95% interval -0.15 to +1.97, p 0.060), which does not pass. Neither range beat E3c or R4c. No shadow is built and nothing is promoted. Tables: `docs/analysis/FORECAST_RESEARCH_2026-12-30.md`.

RULE SHA-256: `adcddad4728764c789d7a72347af0ab998769bff53594a0a2101a49a3b2a4460`
