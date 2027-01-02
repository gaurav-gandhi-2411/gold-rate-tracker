# Architecture

*The sections on pages, silver, the Worker, tests and switches were written on 2026-12-31. The rest was
last verified against the running code 2026-09-26: the step order of `check-price.yml` and
`scrape-tanishq-selfhosted.yml` after the merge-train recovery (#2119). The self-hosted job's
schedule is deliberately not written here, because it is being changed (timed visits, #2078).
Read it from the workflow file and `docs/TANISHQ_TIMED_VISITS.md`.*

## System overview

```mermaid
graph TD
    subgraph ci["GitHub Actions: check-price.yml (cron 37 1-22/3, GitHub-hosted)"]
        GH[Cron trigger] --> MAC[ml/macro.py\nyfinance macro cache]
        MAC --> DRIFT[ml/drift.py]
        DRIFT --> INF[ml/inference.py\nnaive headline + conformal PI h=1]
        INF --> IBJA[ml/ibja.py\nappend IBJA rate]
        IBJA --> CAL[ml/calibration.py\nrefit if due]
        CAL --> DER[scripts/build_ibja_derived_prices.py\ntrend chart's IBJA-based series]
        DER --> SM[ml/scrape_metrics.py\nrolling Tanishq success rate]
        SM --> NOTIF[ml/notifications.py\nntfy alerts, DARK-gated]
        NOTIF --> MET[ml/metrics.py --record]
        MET --> CAD[ml/cadence_metrics.py\nrolling data cadence]
        CAD --> FS[ml/feature_store.py\nappend-only snapshot]
        FS --> PUSH[bot-pr-sync\ncommit-status forward + squash-merge]
    end

    subgraph selfhosted["GitHub Actions: scrape-tanishq-selfhosted.yml (self-hosted runner on GG's laptop)"]
        SGH[Schedule, see workflow] --> SCR[scraper/scrape.js\nPlaywright + Tanishq]
        SCR --> UPD[scraper/update-and-notify.js\nappend prices.json + drop alert]
        UPD --> HEALTH[record job health\ntanishq_selfhosted_health.json\n+ tanishq_scrape_outcomes.jsonl]
        HEALTH --> SPUSH[bot-pr-sync]
    end

    SPUSH -. "prices.json, read at the next cycle" .-> INF
    SPUSH -. "outcomes log" .-> SM

    subgraph scheduled["Weekly / monthly Actions"]
        WB[weekly-backtest.yml\nml/backtest.py + metrics --resolve]
        ED[eval-direction.yml\nml/direction/evaluate.py\nDARK gate re-checked]
        MB[monthly-ibja-backfill.yml\nml/ibja.py backfill]
    end

    subgraph pwa["GitHub Pages (PWA)"]
        IDX[index.html + app.js] --> FCAST[data/forecast.json]
        IDX --> GP[good-price signals\npercentile + trend-residual\n+ support-distance]
    end

    PUSH --> pwa
    SPUSH --> pwa
```

## Component descriptions

### Scraper (`scraper/scrape.js`, `scraper/update-and-notify.js`)
Playwright-based Node.js scraper that navigates Tanishq's gold rate page and extracts 22K/24K/18K prices. On a drop ≥ ₹100, sends an ntfy.sh push notification. Output appended to `data/prices.json`. It runs in its own workflow, `scrape-tanishq-selfhosted.yml`, on a self-hosted runner, not in `check-price.yml`. GitHub-hosted runner IPs are blocked by Cloudflare. The job was split out in the 2026-09 audit: while it sat queued on the self-hosted runner it held `check-price.yml` runs open for hours, and GitHub then dropped that workflow's next scheduled triggers. The job always records its outcome to `data/tanishq_selfhosted_health.json` (read by the T12 alert in `ml/notifications.py`) and `data/tanishq_scrape_outcomes.jsonl` (read by `ml/scrape_metrics.py`). The two workflows are decoupled: `ml/inference.py` uses whatever Tanishq reading is in `prices.json` when its cycle starts.

### Macro features (`ml/macro.py`)
Downloads daily macro data (gold spot GC=F, USD/INR, 10Y yield, DXY, Sensex, VIX) from yfinance with retry logic. Caches to `data/macro_cache.parquet` (gitignored). Falls back gracefully if yfinance is unavailable. Feeds `ml/drift.py` and the direction dataset, not the price forecast itself (the naive headline needs no features; Chronos is univariate).

### Inference (`ml/inference.py`)
The production forecast orchestrator, run once per cycle. In order: reads the latest `prices.json` reading for the current price; computes the displayed conformal prediction interval at `horizon_idx=0` (h=1, next trading day — see ADR 022/023 below) from the last 30 `backtest.json` folds, and a separate h=5 interval purely to floor `ml/volatility.py`'s realized-vol estimate; selects the displayed price per **ADR 025**'s source hierarchy — IBJA-calibrated by default, upgraded to the Tanishq scrape only when it's fresher than `_STALE_THRESHOLD_H` (8h; Tanishq being older than that is the expected steady state under its sustained Cloudflare block, not an error — see ADR 021 for the underlying calibration mechanics); builds the **naive headline** (`predicted_22k = current price` — a flat-hold forecast, ADR 012); reads (never computes) the Chronos-directional companion block from `data/chronos_probe.json`; calls `ml/drivers.py` for driver attribution (non-blocking — a failure here never breaks inference); writes `data/forecast.json`.

**Ordering note:** this step runs *before* the IBJA-append and calibration-refit steps later in the same cycle (`check-price.yml`), so each cycle's `forecast.json` reads `calibration.json` as it stood at the *end of the previous* cycle, not values refreshed this cycle. Observed directly from step order, not a documented design decision.

### Forecast engine — Chronos (retired, [ADR 084](adr/084-retire-the-chronos-5-day-model.md))
**History, not the live pipeline.** Five days ahead the model was less accurate than assuming no change (306 folds), so it was retired in 2026-12: nothing runs the probe or reads `data/chronos_probe.json` (kept as a frozen record), and the code is in `archive/chronos/`. The paragraph below describes it as it ran.

`amazon/chronos-bolt-tiny`, pinned revision, loaded **zero-shot via `from_pretrained`** — there is no training step for the price forecast. `run_probe()` (the CI entry point, `python -m ml.chronos_forecast --probe`) loads the IBJA daily series, produces a p10/p50/p90 5-day-ahead quantile forecast (single deterministic call, not multi-sampled — ADR 020), classifies a lean direction, optionally applies the IBJA→Tanishq calibration, and always writes `data/chronos_probe.json` — even on failure, with a `status` field (`insufficient_context` / `model_load_failed` / `forecast_failed` / `success`) so downstream consumers can tell degraded from healthy. This module writes exclusively to `chronos_probe.json`; it never touches `forecast.json` directly — `ml/inference.py` reads the probe and folds it in as a secondary "lean" companion alongside the naive headline.

### Direction classifier (`ml/direction/{gate.py, models.py, dataset.py, evaluate.py}`)
A separately-evaluated directional signal, gated behind two statistical checks (`ml/direction/gate.py`): a probability gate (≥30 walk-forward folds, statistically significant vs. always-predict-up, better Brier score and accuracy than the naive baseline, ECE ≤ 0.10) and a stricter timing gate on top of it. Neither currently passes — this is the **DARK** state referenced elsewhere in this repo's docs/UI: not a literal status field written anywhere, but the honest, documented outcome of the gate. Run weekly (`eval-direction.yml`) via `ml/direction/evaluate.py`, which walk-forward evaluates logistic regression, LightGBM, and a persistence baseline for h=1 and h=2, and writes `data/direction_baseline.json` + `data/direction_eval_history.jsonl`. The PWA does not read this file — the frontend's "Off — not yet reliable" copy (`app.js::renderMethodology`) is a manually-written reflection of the gate's current outcome, not a live runtime read.

### Conformal prediction interval (`ml/inference.py::_compute_conformal_pi`)
Per [ADR 022](adr/022-conformal-pi-horizon-fix.md), the displayed band uses **h=1** (next trading day) — matching what `ml/metrics.py`'s coverage check actually measures — rather than the earlier h=5 framing, cutting the displayed band width roughly in half. [ADR 023](adr/023-correct-adr022-validation-claim.md) is a follow-up correction to ADR 022's own validation claim: because the backtest fit window and the live-decision check window nearly fully overlap, the 84.7% coverage figure cited there is a retrospective sanity check, not independent out-of-sample evidence — `data/coverage_metrics.json`'s prospective post-2026-07-17 track is the eventual genuine OOS evidence. No code changed for ADR 023; it corrects a claim, not a computation.

### IBJA↔Tanishq calibration (`ml/calibration.py`, `ml/ibja.py`)
`ml/calibration.py::fit_calibration` fits a `HuberRegressor` (robust to lag-artefact outliers) mapping IBJA's per-gram rate to Tanishq's 22K retail price — a scale/offset calibration, not a full premium model, requiring ≥30 overlapping days before it's trusted (currently valid: R²=0.96, n=51+). Auto-refits every 10 new pairs. Per **ADR 025** (inverting ADR 021's original fallback framing now that Tanishq's block is sustained rather than occasional), this calibrated estimate is the **primary** displayed price whenever the Tanishq scrape isn't fresher than 8h; a fresh scrape is an enrichment that overrides it with a directly-confirmed reading. The display gate itself is a generous 14-calendar-day backstop (`_IBJA_DISPLAY_MAX_AGE_DAYS`) — deliberately loose since IBJA publishes ~5x/week and genuinely showing something honestly dated beats falling back early. Separately, `ml/ibja.py::compute_ibja_gap_business_days` measures IBJA's own freshness in **business days** (weekends never count — IBJA doesn't publish Sat/Sun/govt holidays) to drive the T9/T9_ESCALATE alerts in `ml/notifications.py`, so a normal weekend carry-forward never false-alarms but a genuine multi-day IBJA outage does. `ml/ibja.py` fetches daily AM/PM rates from ibjarates.com each cycle and separately supports a monthly 30-day PDF backfill (`monthly-ibja-backfill.yml`).

### Good-price descriptive signals (`app.js`)
Three deterministic, purely descriptive supporting lines under the "is today a good price?" card — none of them forecast or recommend:
- `computeGoodPriceSignals` — today's price percentile within the last 30 days, four-tier verdict (cheap / below-mid / mid / high).
- `computeTrendResidual30d` — a Theil-Sen trend fit over the last 30 days; how far today sits from that trend, distinguishing "cheap and still falling" from "cheap and stabilizing."
- `computeSupportDistance90d` — distance from the trailing 90-day low, added 2026-07-18 after confirming it isn't redundant with the trend-residual (r≈0.48 correlation on real history) — catches the case where the trend-residual alone can't tell "falling but mid-range" from "falling and sitting on the 90-day floor."

### PWA (`index.html`, `app.js`, `service-worker.js`)
Progressive Web App served from GitHub Pages, scoped by `_config.yml` to just the app surface (see the repo/deploy cleanup, 2026-07-18). Reads `data/*.json` directly. Two independent freshness guards: a UI-facing stale banner + freshness pill (`app.js::renderStaleBanner`/`renderFreshness`) that trust `forecast.price_source` — honestly labeling "estimated retail (calibrated from IBJA)" when that's the primary path (with an explicit "as of {weekday} close" qualifier on weekend/holiday carry-forward), and only falling to the genuine "may be outdated" copy when IBJA itself is beyond its display backstop — and a CI-facing `scraper-canary.yml` (weekly + on scraper-path PRs) that runs a live scrape against the real Tanishq page to catch DOM/selector breakage before it reaches production (independent of whether Tanishq is currently reachable in production).

### Pages, languages and themes (`scripts/build_hi_page.py`, `silver.js`, `tools.js`, `theme.js`)
`index.html` is the only page written by hand. `scripts/build_hi_page.py` writes `/hi/`, `/tools/`, `/silver/`, their Hindi versions and `sitemap.xml` from it; CI fails when one is out of date (`--check`). All pages share one header, one service worker and one set of strings (`i18n.js`). The theme is the reader's stored choice, else the device's; without JavaScript, the device's.

### Silver (`ml/silver.py`, `ml/silver_movers.py`, `ml/silver_shop.py`)
IBJA's 999 rate, read by `check-price.yml` for display only: no gold forecast reads silver (a test checks this). The history is stored encrypted and published while `silver_history` in `flags.js` is on. One jeweller's listed silver rate is collected by `shadow-fusion.yml` and shown only while `silver_shop_price` is on (ADR 059). What the silver page has and lacks against the gold page: [SILVER_PARITY.md](SILVER_PARITY.md).

### The Worker (`worker-deadman/`)
A Cloudflare Worker, ticking outside GitHub. It starts `check-price.yml` when no run has started inside one of its windows (`WINDOWS` in its source; `/status` lists the live ones), and it sends the page when `forecast.json` gets old. Merged is not deployed: only `npx wrangler deploy` from `master` changes what runs.

### Background tests and looks
A candidate for the live forecast or range is written down first (an ADR with its rule frozen), then runs unseen on live data, then is read once, on the day its rule names.

| Test | Workflow | Read by |
|---|---|---|
| Hourly model variants (ADR 076, 077) | inside `check-price.yml` | `adr076-look.yml`, `adr077-look.yml` |
| P4 and the premium-aware bands (ADR 082) | inside `check-price.yml` | `adr082-look.yml`, then `scripts/apply_adr082_look.py` |
| Range W2 (ADR 074) | inside `check-price.yml` | `w2-read.yml` |
| Issue times near the rate (ADR 085) | `shadow-085.yml` | its first read, early February 2027 |
| Shop price when the laptop is off (ADR 086) | `shadow-086.yml` | at 30 cases, or 2027-04-30 |
| Silver forecast (ADR 088) | `shadow-088.yml` | about 2027-01-27 |
| Tanishq's last price moved by Malabar's change (ADR 090) | `shadow-090.yml` | about the middle of May 2027, at the latest 2027-07-31 |

Their records are encrypted or on the `shadow-data` branch, and nobody reads them early. A live model that keeps missing is taken off by itself (ADR 068).

### Switches
| To stop | Do this |
|---|---|
| A feature on the page | its line in `flags.js` to `false`, and a new version in `service-worker.js` |
| Reading a jeweller | `config/retailers.json` ([RETAILER_TAKEDOWN.md](RETAILER_TAKEDOWN.md)) |
| Publishing IBJA's silver history | `silver_history: false`, and delete `data/silver_history.json` |

### Bot-PR merge flow (`.github/actions/bot-pr-sync`)
Every scheduled workflow above writes data and pushes via this composite action rather than pushing to `master` directly (branch protection). It force-pushes to a reused bot branch, resolves the PR by number (not branch name, to avoid picking up a stale merged PR), explicitly dispatches `lint.yml` (a `GITHUB_TOKEN`-authored PR doesn't auto-trigger `pull_request` workflows), polls for both required checks to go green, then merges with a real-user PAT (branch protection blocks `github-actions[bot]`'s own merge even with green checks).

## Retired components

These were part of the pre-Phase-3 architecture (last live 2026-05-19, replaced by [ADR 014](adr/014-production-architecture.md) / PR #29, 2026-05-20). Kept here as historical record — none of this runs today:

| Component | What it was | Why retired |
|---|---|---|
| `ml/forecast.py`, `ml/training/train_lgbm.py`, `ml/models/lgbm.py` | LightGBM (mean + p10/p90 quantile) trained on scraped + Yahoo-seeded history, ensembled with ONNX TFT/N-BEATS | Naive headline (ADR 012) matched or beat it on walk-forward MAE with far less complexity and no training-drift risk |
| `ml/regime.py` | Gaussian HMM regime detector, feature for LightGBM | Zero splits in any LightGBM model — confirmed dead weight (`docs/FEATURE_INVENTORY.md`) before the model itself was retired |
| `ml/daily_summary.py` | Standalone trigger-based ntfy notification system | Superseded by `ml/notifications.py`'s Chronos-directional-signal triggers |
| `ml/ensemble.py`, `ml/promotion.py`, `ml/compare_feature_sets.py` | Champion/challenger ONNX promotion pipeline | No longer applicable — Chronos is a fixed pretrained model, not trained/promoted per run |
| MLflow (`docker-compose.yml`'s `mlflow` service, `ml/tracking.py`) | Local experiment tracking for LightGBM/TFT/N-BEATS training runs | Removed in [ADR 024](adr/024-remove-mlflow-hydra-scaffolding.md) — zero production callers, and `mlflow` was never in any requirements file (uninstallable in CI regardless) |
| Hydra configs (`ml/config.py`, `configs/`) | Composable YAML config loader for the training pipeline | Removed in [ADR 024](adr/024-remove-mlflow-hydra-scaffolding.md) — zero production callers, and had been silently broken for two months (its default config referenced `configs/model/ensemble.yaml`, itself deleted in PR #29) |

## Data flow

```
Tanishq page ──(scrape, every 3h)──► prices.json
ibjarates.com ──(fetch, every 3h + monthly PDF backfill)──► ibja_rates.parquet ──► calibration.json (HuberRegressor refit)
yfinance ──► macro_cache.parquet / macro_status.json

prices.json + backtest.json (h=1 conformal PI) + calibration.json
  ──► ml/inference.py ──► forecast.json (naive headline + IBJA fallback)
  ──► ml/notifications.py (DARK-gated triggers) ──► ntfy push + notification_state.json
  ──► ml/metrics.py --record ──► metrics_history.json
  ──► ml/feature_store.py ──► feature_store/snapshots.parquet

weekly:  ml/backtest.py ──► backtest.json;  ml/metrics.py --resolve ──► metrics_history.json, coverage_metrics.json
weekly:  ml/direction/evaluate.py (DARK gate re-checked) ──► direction_baseline.json, direction_eval_history.jsonl

forecast.json + prices.json + backtest.json + coverage_metrics.json
  ──► app.js (PWA) ──► good-price signals (percentile, trend-residual, support-distance), today's-read synthesis, stale banner, methodology card
```

## Key constraints

| Constraint | Reason |
|---|---|
| No AI forecasting model in the pipeline | Chronos-Bolt-Tiny (ADR 015) lost to "no change" at 5 days and was retired (ADR 084); a new model needs its own pre-registered test |
| Naive headline as the primary forecast | Matched/beat LightGBM on walk-forward MAE; honest-baseline norm (ADR 005) — the baseline IS the model when it wins |
| Direction signal gated behind statistical checks, currently DARK | Neither gate clears; shipping an ungated directional claim would misrepresent confidence the model doesn't have |
| Conformal PI at h=1 | Matches what's actually validated (ADR 022) — the displayed band and the coverage check must agree on horizon |
| IBJA calibration only after ≥30 overlap days | Fewer points make the `HuberRegressor` fit unstable; the fallback price would carry unstated uncertainty |
| GitHub Pages scoped via `_config.yml` | Legacy Jekyll build serves the whole repo by default — internal docs/ML source had no reason to be reachable at the app's own URL |
| No Dagster/Airflow | Right-sized for a single univariate series (ADR 002) |
