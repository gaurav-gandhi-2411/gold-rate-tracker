# ADR 084: Retire the Chronos 5-day model

Status: accepted by GG on 2026-12-18. Step 1 (the pages) is merged; step 2a (the Python producers) is
this change; step 2b (workflow steps, dependency, archive) is not done. See "What is not done yet".

## Context

Since ADR 012 the site has carried a small AI forecasting model next to the headline: Chronos-Bolt-Tiny
(`amazon/chronos-bolt-tiny`, pinned revision `a0e552de`), run on the IBJA 22K series at a 5-day horizon.
Its output reached users as a direction status line and as the accuracy paragraphs on the "How we know"
page, and it fed `forecast.json` (`chronos_companion`), `backtest.json`, and the T1/T2/T5/T7 alert gates.

Its measured record, from `data/backtest.json` at origin/master (`df11e71c`), weekly backtest run
**2026-12-13T15:14:08Z**, model `amazon/chronos-bolt-tiny@a0e552de`, 306 walk-forward folds at h=5
(VERIFIED: read from that file when this ADR was written):

| measure | Chronos | no-change (naive flat hold) |
|---|---|---|
| 5-day mean absolute error, Rs/g | 291.33 | 243.13 |
| 5-day direction accuracy | 0.4673 | 0.5 (by convention, no signal) |
| paired Wilcoxon signed-rank p (Chronos vs naive error) | reported as 0.0 | n/a |

The Wilcoxon figure is stored rounded to four decimals, so "0.0" means below 0.00005; the paired median
difference is +27.9 Rs/g (Chronos worse). Chronos was less accurate than assuming no change on error, and
below a coin flip on direction. This continues the record in ADR 019 (direction below the base rate) and
ADR 020 (degenerate consensus gate). Nothing the model produced was ever promoted to the headline.

GG decided on 2026-12-18 to retire it.

## Decision

Retire the Chronos 5-day model from everything live, in three steps.

1. **Pages (done, PR #4844, merged as `df11e71c`).** `app.js` and `how-we-know.js` no longer read any
   Chronos field. The direction status is driven from the existing single source of truth for the
   direction signal, and the 5-day accuracy paragraphs are replaced by one dated sentence with no live
   numbers.
2. **Producers (2a, this change).**
   - `ml/inference.py` no longer reads `data/chronos_probe.json` and no longer writes the
     `chronos_companion` block to `forecast.json`; `_build_chronos_companion` is removed. Every other key
     is unchanged (before/after run on identical inputs, diffing `forecast.json` with that one key
     removed: identical). `model_fallback` stays as a key, now always `false`.
   - `ml/backtest.py` is naive-only and imports nothing from `ml.chronos_forecast`. It still writes every
     field a live reader uses: `mae_5d_avg_naive` (how-we-know.js gates its accuracy section on it),
     `naive_error_recent` (inference's conformal range), `p3_past_errors` (the main page chart),
     `backtest_run_at`, `n_folds`, `schema`, and the per-fold naive error. `model_version` is now
     `naive_flat_hold`. Dropped: `mae_5d_avg_chronos`, `mae_chronos_per_h`, `dir_acc_5d_chronos`,
     `pi_coverage_80_*`, `decision_acc`, `peak_timing_err_days_median`, `paired_diff_median`,
     `wilcoxon_signed_rank_p`, and the per-fold Chronos error, range hit and direction call.
   - `ml/notifications.py`: `compute_chronos_lean` and `compute_dir_acc_30f` are removed (the lean fed only
     the `--simulate` printout). T1, T2 and T7 no longer skip when the Chronos probe did not succeed, and
     T5 no longer fires on a failed probe (it still fires on `forecast.model_fallback`, which is now
     always false, so T5 is dormant). With the probe succeeding on every run today this changes no alert
     that is sent now; it stops a missing or stale probe file from silencing T1/T2/T7 and from sending T5
     daily once step 2b removes the probe.
   - The model scorecard (`scripts/build_model_scorecard.py`) drops its Chronos row and
     `scripts/analysis_scorecard.py` its Chronos section, since the fields they read are gone.
3. **Workflows, dependency, archive (2b, a separate change).** Remove the check-price "Run Chronos probe"
   step and its weights cache (measured median 10 s per run over the last 20 successful runs, measured by
   the coordinating session, not re-measured here), remove the weekly-backtest Chronos cache, drop
   `chronos-forecasting` (and the 21 packages only it pulled in) from `ml/requirements.txt` and
   `ml/requirements-inference.lock`, and list `torch` directly instead (it stays: the MLP leg of the
   `nextfix_ridge_mlp_v1` shadow in `ml/nextfix.py` imports it; corrected in 2b, the first draft said to
   drop it), and
   move `ml/chronos_forecast.py` and the frozen research code that imports it (`ml/experiments/horizon_sweep.py`,
   `ml/range_forecast/chronos_model.py`, `scripts/run_phi7c.py`, `scripts/analysis_range_forecast.py`) to
   `archive/` so what a frozen ADR depends on stays reproducible.

## Consequences

- Users see no model forecast of any kind from Chronos. The headline, its conformal range, the
  next-fix forecasts and the direction signal are unchanged.
- check-price and the weekly backtest become lighter once 2b lands; until then they still run the probe
  and install the dependency, and the probe's output file is simply not read.
- `data/backtest.json` loses its Chronos fields only when the weekly backtest next runs. Until then the
  committed file still carries them, and every reader tolerates both shapes. The "model" the file names
  changes from Chronos to `naive_flat_hold`.
- The scorecard loses its Chronos row on its next weekly build; `docs/MODEL_SCORECARD.md` is regenerated
  by the docs-refresh workflow, not by hand.
- `ml/experiments/horizon_sweep.py` called `run_backtest(series, pipeline, ...)` to score Chronos at other
  horizons. `run_backtest` no longer takes a pipeline, so the sweep now has its own copy of the old fold
  loop (same folds via `yield_folds`, same forecast call, failed folds skipped; pinned by a stub test)
  and can still be re-run. Step 2b archives it with the Chronos module.
- Cost of the decision: the "AI model" claim and its history now live only in ADRs and the archive.

## What is not done yet

- Step 2b (the workflow steps, the cache steps, the dependency and lock, and the archive move to
  `archive/chronos/`) is its own PR because it changes `check-price.yml`. Until it merges, the probe still
  runs in check-price and still writes `data/chronos_probe.json`. The committed file is kept as a frozen
  record and stays valid against its schema.
- The first weekly backtest after 2a will be the first run of the naive-only `ml.backtest`; this change
  was tested on synthetic data, not on the real IBJA parquet (not available to the author's checkout).
- `docs/MODEL_SCORECARD.md`, `data/forecast.json` and `data/backtest.json` are generated and are not
  edited here; they change on their next scheduled run.
- Hindi/English copy on the pages was handled in step 1 and is not touched here.

## Alternatives

- **Keep the model running and only hide it.** Rejected: it costs about 10 s per check-price run plus the
  torch install, and a hidden but live model keeps four alert gates and the scorecard coupled to a
  component with no value.
- **Retrain or swap in another forecaster.** Not pursued: the record is a no-change baseline that nothing
  tested has beaten at 5 days; a new model needs its own pre-registered test, not an inherited slot.
- **Retire in one change.** Rejected for risk: pages first, producers second, workflow and dependency last,
  so each step can be reverted alone and no live reader is ever left pointing at a removed field.
