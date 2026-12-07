# ADR 080: pre-registration of the E1-E6 model-experiment family (ranges and point models)

Status: stage 1 (frozen metrics, thresholds, family and hash) registered 2026-12-06 18:30Z; GG's priority reset of 2026-12-06 (item 2.2).
Binding when the PR that carries it merges with the hash below. Inert: no module imports `ml/experiment_family.py`. Nothing here has
been scored; the backtests (analysis-only, CI) and shadow jobs are later PRs.

## Context

The live 80% range held on 25 of 37 folds (67.6%, Wilson [51.5, 80.4]; `docs/analysis/RANGE_DIAGNOSIS_2026-12.md`, CI run 47640795641).
The best-supported driver is that the band is too narrow for current volatility at a 10-14 hour horizon; late forecasts, bias and
weekend gaps showed no evidence at n = 37. Narrowing honestly needs a shorter horizon or a better point forecast. GG approved an
experiment programme; this ADR fixes how it will be judged before any of its data is scored.

## Decision

1. **Methods** (exact definitions in `RULE["methods"]`): the current band; B1 (ADR 079 as amended); E1 parity point model
   `k x gold_usd x usdinr` with `k` an EWMA of the recent fix/parity ratio; E2 horizon-aware updating (forecasts for each fix issued
   after the US close, ~06:30, 09:00, 11:00 IST for the AM fix and ~14:00, 16:00 IST for the PM fix); E3 band sized by time and
   volatility (this is B2: conformal quantiles on `residual / (sigma x sqrt(hours to fix))`, sigma from fast and slow realised volatility
   of world gold in INR and GVZ); E4 premium model (`k` drift: trend, duty-change events, calendar effects; a feature stays only if it
   helps out of sample); E5 direct quantile regression compared with E3.
2. **E6 (MCX gold futures) is not registered as testable.** Checked 2026-12-06 (one web search): the only MCX data found is licensed
   through vendors (TrueData: redistribution or public display needs written permission from the exchange) and broker APIs whose
   free-access claim is an unofficial forum post; MCX's own terms page was not found. No free, terms-compliant source is verified, so E6
   is excluded until one is, by its own amendment. Nothing is scraped.
3. **Data and leak control.** Range backtest: daily GC=F x USDINR=X parity log moves from the first date both exist on Yahoo (the
   existing yfinance path) to the last complete day; the real start date is reported. It tests the world-price component only, not the
   Indian premium; transfer to the IBJA band is the shadow stage's job. Point backtest: IBJA daily fixes with inputs known at each
   decision instant. Every input has a known-at time (a daily bar of date d: d 22:00Z, which is later than the 18:30Z COMEX
   settlement and the ~21:15Z ^GVZ close); the leak guard must pass; training ends at least one horizon before each test origin;
   rolling-origin and forward-only. ^GVZ is a new series from the existing provider: research use only, a live use needs GG's approval
   of the data source.
4. **Metrics.** Ranges: primary = mean Winkler interval score (alpha 0.2), paired by fold; reported: coverage, Wilson 95% interval,
   mean width, and all three by calm vs volatile regime (volatile = EWMA volatility above the 67th percentile of the volatility seen
   strictly before it) and by horizon (1, 2, 3, 5 business days). Gates, all required for a range: coverage in [0.72, 0.88], Wilson
   interval contains 0.80, mean width at most 1.10x the current band's (the ADR 079 amended rule). Points: primary = MAE paired by
   fold; reported: direction accuracy and error by hours to the fix.
5. **Test and multiplicity.** One-sided Diebold-Mariano on the paired loss differential, Newey-West (Bartlett) HAC variance with lag
   `floor(4 (n/100)^(2/9))`, Harvey-Leybourne-Newbold correction, Student t with n-1 df; alternative: the challenger is better.
   **Benjamini-Hochberg at q = 0.05 over exactly these 8 confirmatory tests:** R1 E3 vs current, R2 E5 vs current, R3 B1 vs current
   (Winkler); P1 E1 vs P3, P2 E1 vs hold, P3 E2 vs P3, P4 E2 vs hold, P5 E4 vs E1 (MAE). Everything else (E6, every by-regime and
   by-horizon table, E3 vs E5) is exploratory: reported, never promoted on.
6. **Shadow and promotion.** A variant starts forward shadow only if its family test is rejected by BH and, for ranges, the three
   gates hold. Ranges go live by ADR 079 as amended (at least 15 paired forward days, own registration instant); points only by
   rule v7 against P3; demotion protections from day one; each promotion is announced in the daily summary with measured numbers.

## Registration (stage 1, 2026-12-06)

`ml/experiment_family.py` carries the frozen `RULE`; its SHA-256 (canonical JSON, checked by `tests/test_adr080_experiment_family.py`):

`6c0f70fa212194b82706fd5bb188d6b27f8963b0b476bb422c67d81de93ffed0`

### Amendment log (all dated before any experiment was scored; none was scored at any of these times)

| # | Date (UTC) | Hash | Reason |
|---|---|---|---|
| draft | 2026-12-06 18:30Z | `ca2b74b05c414f6161e1ef8116af5176437d9fbbe4388db80f9920d5f48ca6ec` | First draft. It named E3 and E5 but left their exact sigma formulas open. |
| 1 | 2026-12-06 ~18:35Z | `21f5ab01881c9d27a6276d700ce26910fd1beb1c2bc3a16b38ddfbd8bb5a276e` | Found while writing the range backtest: without exact formulas the backtest author (me) would choose them, which is a forking path. `RULE["range_backtest_spec"]` now fixes them: every range method is `w = q x sigma x sqrt(h)`, q the 80% quantile of the standardised absolute error over the last 60 resolved origins; current sigma = EWMA half-life 10 days; B1 = max of half-lives 10 and 3; E3 = max(10, 3, GVZ/100/sqrt(252)); E5 = quantile regression, tau 0.80, over the last 500 resolved origins. |
| 2 | 2026-12-06 ~19:00Z | `74bf4872f384e6f50fbeea9d3f6fc58859768bb8c9c834e6dd1e1772e249086f` | GG's instruction: the daily 2000-2026 run tests 1, 2, 3, 5 business days, but the product question is hours to the fix (overnight forecasts are 10-14 h ahead). Adds `RULE["intraday_arm"]`: hourly GC=F and USDINR=X from Yahoo (about 2 years), forecasts issued at E2's issue times for each AM/PM fix, coverage, mean width and Winkler by hours-to-fix bucket ([1,3], (3,6], (6,10], (10,14]). Exploratory: the family stays at 8 tests. |
| 3 | 2026-12-06 ~19:30Z | `6c0f70fa212194b82706fd5bb188d6b27f8963b0b476bb422c67d81de93ffed0` | Writing the intraday script exposed three data-validity choices amendment 2 left open: drop an origin whose last known bar at issue or fix is older than 3 h; count an hourly return in the volatility only if its bar follows the previous one by at most 3 h; score only origins where every method has a band. Fixed now, before any scoring, so the script does not choose them. |

`ml/experiment_family.py` keeps the three superseded hashes in `SUPERSEDED_SHA256`; a test pins them and checks they appear here.

No experiment result existed at any amendment (enumeration: the backtest scripts exist only in open PRs #4420 and later and have never been
run; no report or file in `data/` holds a result for E1-E6). The numbers do not change after the first result exists.

### Intraday arm (amendment 2)

Hourly GC=F and USDINR=X bars (yfinance, about 2 years; real first/last bar reported). Targets: `ln P(fix) - ln P(issue)` for AM fix
06:30Z and PM fix 11:30Z. Issue times (UTC): AM 22:15 previous day, 01:00, 03:30, 05:30; PM 22:15 previous day, 06:30, 08:30,
10:30 (E2's IST times converted); origins over 14 h (weekend gaps) are dropped. Methods as in the daily arm with `w = q x
sigma_hourly x sqrt(hours)`, half-lives 240 and 72 hourly bars, q from the last 60 resolved origins of the same bucket. Reported by
hours-to-fix bucket [1,3], (3,6], (6,10], (10,14] and by AM/PM: coverage, Wilson, mean width, Winkler. Exploratory: it does not enter the
family of 8 and can only mark a variant as not reliable at a horizon.

## Notes (not part of the frozen rules; not in the hash)

- 2026-12-06, GG's decision: **^GVZ is approved as a live input, conditional on E3 (or any ADR 080 range variant that uses it) passing
  its pre-registered promotion rule** (BH rejection, the three gates, then ADR 079 as amended). It comes from the same provider as
  GC=F, is free and adds no new terms. This replaces the research-only caveat in point 3 for that case; until a variant passes,
  nothing live reads ^GVZ.

## What this does not decide

The backtest scripts, their CI runs and report (`docs/analysis/MODEL_EXPERIMENTS_2026-12.md`), the shadow jobs, any live use, and the
product flag (2.5). Each is its own PR.

## Consequences

Eight tests at q = 0.05 means a nominal expected false discovery rate of 5% among the rejected, not 5% per test; with the point
backtest's modest n, several real improvements may fail to clear BH. That is accepted. The range backtest on daily world parity has a
large n but answers a narrower question than the live band (no premium, daily not intraday horizons), so a pass there is a reason to
shadow, not a promotion.

## Alternatives

Test each variant at 0.05 without correction: rejected (forking paths, eight chances). Pick the best of many fast half-lives or
quantile models after seeing results: rejected (ADR 079's reason). Register E6 on a scraped MCX page: rejected (terms).
