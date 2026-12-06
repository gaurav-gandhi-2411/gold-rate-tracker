"""ADR 080 stage 1: the frozen registration of the E1-E6 model-experiment family. INERT.

Nothing imports this module. It carries the pre-registered metrics, thresholds, the list of confirmatory
tests (the Benjamini-Hochberg family) and their SHA-256, so none of them can move after any experiment
data is scored, plus the pure BH procedure. The backtest scripts (analysis-only, CI) and the shadow jobs
are later PRs; every promotion goes through ADR 079 (ranges, amended) or rule v7 (points, against P3).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_AT = "2026-12-06T18:30:00Z"

RULE: dict[str, Any] = {
    "adr": "080",
    "amendment": 3,
    "data": {
        "range_backtest": "daily world gold (GC=F) x USD/INR (USDINR=X) parity, log moves, from the first date both "
        "exist on Yahoo (via the existing yfinance path) to the last complete day; the actual start date is "
        "reported, not assumed. Tests the size and horizon behaviour of the world-price component only.",
        "point_backtest": "IBJA daily fixes (AM and PM) with the macro and intraday inputs known at each decision instant",
        "known_at": "every input carries a known-at time; for a daily bar of date d it is d 22:00Z for GC=F, "
        "USDINR=X and ^GVZ (conservative: the latest US settlement, 18:30Z, and ^GVZ close, ~21:15Z, are earlier)",
        "leak_guard": "no input with known_at after the decision instant; ml/leak guard must pass",
        "embargo": "training data ends at least one horizon before the test origin; rolling-origin, forward-only",
    },
    "methods": {
        "current": "the live conformal band (EWMA volatility half-life 10 days, q = 80% quantile of |err|/(vol x pm0) over the last 60 folds)",
        "B1": "ADR 079 as amended: max(vol_slow, vol_fast), fast half-life 3 days",
        "E1": "parity point model: next fix = k x gold_usd(latest bar) x usdinr(latest bar); k = EWMA of the recent fix/parity ratio",
        "E2": "horizon-aware updating: AM fix forecast issued after the US close, ~06:30, 09:00 and 11:00 IST; PM fix at ~14:00 and 16:00 IST",
        "E3": "band sized by time and volatility (this is B2): conformal quantiles on residual/(sigma x sqrt(hours to fix)), "
        "sigma from fast and slow realised volatility of world gold in INR and GVZ",
        "E4": "premium model: k drift from recent trend, duty-change events and calendar effects; a feature is kept only if it helps out of sample",
        "E5": "direct quantile regression on standardised returns, compared with E3",
        "E6": "MCX gold futures as a during-the-day input: NOT registered as testable; no verified free, terms-compliant "
        "source exists (2026-12-06 search found only licensed vendor feeds whose terms forbid redistribution)",
    },
    "regimes": {
        "volatile": "EWMA volatility at the decision time above the 67th percentile of EWMA volatility over data strictly before it",
        "calm": "otherwise",
        "horizons_range_backtest_business_days": [1, 2, 3, 5],
    },
    "range_backtest_spec": {
        "unit": "target y = ln P(t+h) - ln P(t) for parity P = GC=F x USDINR=X; forecast centre 0 (random walk); "
        "interval [-w, +w]; h in business days; decision origin t uses data known at t only",
        "common": "every method: w = q x sigma_t x sqrt(h), q = 80% quantile of |y|/(sigma x sqrt(h)) over the last "
        "60 RESOLVED origins (origin t' with t' + h <= t, which is the embargo), at least 20 required; the same "
        "sample of origins for every method (those where all methods and GVZ exist)",
        "current": "sigma = EWMA daily-return volatility, half-life 10 days",
        "B1": "sigma = max(EWMA half-life 10, EWMA half-life 3)",
        "E3": "sigma = max(EWMA half-life 10, EWMA half-life 3, GVZ/100/sqrt(252)); GVZ of date d known at d 22:00Z",
        "E5": "quantile regression, tau 0.80, of z = |y|/(sigma_slow x sqrt(h)) on [1, ln(sigma_fast/sigma_slow), "
        "ln(sigma_gvz/sigma_slow)] fitted on the last 500 resolved origins (at least 250), w = fitted quantile x "
        "sigma_slow x sqrt(h), floored at 0",
        "volatility": "EWMA of squared daily log returns with the stated half-life, recursion seeded with the first 20 returns' variance",
    },
    "intraday_arm": {
        "why": "the product question is HOURS to the fix (overnight forecasts are 10-14 h ahead), not business days; "
        "E2 and E3 depend on sigma x sqrt(hours), which the daily arm cannot test",
        "data": "hourly GC=F and USDINR=X bars from Yahoo (yfinance interval 1h, about 2 years available; the real "
        "first and last bar are reported); a bar stamped t is known at t + 1h; the value 'at time T' is the last "
        "bar known at T; ^GVZ daily value of date d known at d 22:00Z",
        "targets": "y = ln P(fix time) - ln P(issue time) for parity P = GC=F x USDINR=X, centre 0, interval [-w, +w]; "
        "AM fix time 06:30Z, PM fix time 11:30Z (the IBJA publish times in ml/nextfix.py)",
        "issue_times_utc": {
            "AM": ["22:15 previous day", "01:00", "03:30", "05:30"],
            "PM": ["22:15 previous day", "06:30", "08:30", "10:30"],
            "note": "E2's issue times converted from IST (06:30, 09:00, 11:00 IST for the AM fix; 14:00, 16:00 IST for the PM fix) "
            "plus the after-close issue for each fix; an origin whose issue-to-fix wall time exceeds 14 h (a weekend gap) "
            "is dropped, not scored",
        },
        "hours_to_fix_buckets": ["[1,3]", "(3,6]", "(6,10]", "(10,14]"],
        "validity": "an origin is dropped if the last bar known at the issue time or at the fix time is older than 3 h "
        "(market closed); an hourly return enters the volatility only if its bar follows the previous bar by at most 3 h "
        "(a return across a closure is not an hourly return); volatility needs 20 valid returns; the sample scored is "
        "the origins where every method has a band",
        "methods": "the same four as the daily arm with w = q x sigma_hourly x sqrt(hours to fix): sigma_hourly = EWMA of "
        "squared hourly log returns, half-lives 240 bars (slow, about 10 days) and 72 bars (fast, about 3 days); "
        "current = slow; B1 = max(slow, fast); E3 = max(slow, fast, GVZ/100/sqrt(252)/sqrt(23)); E5 = tau 0.80 "
        "quantile regression as in the daily arm; q = 80% quantile of the standardised absolute error over the last "
        "60 resolved origins of the SAME hours-to-fix bucket (resolved = fix time at or before the issue time, at "
        "least 20 required); E5 window 300 resolved origins, at least 150 (about 2 years give fewer origins than the daily arm)",
        "reported": "coverage, Wilson 95% interval, mean width and mean Winkler (alpha 0.2) per method per hours-to-fix bucket, "
        "per fix (AM/PM) and pooled; the three gates per bucket",
        "status": "exploratory: not one of the 8 confirmatory tests and it does not change the family size; it can only "
        "weaken a case (a variant whose coverage in any bucket falls outside [0.72, 0.88] is reported as not reliable "
        "at that horizon)",
    },
    "range_metrics": {
        "primary": "mean Winkler interval score at alpha 0.2, paired by fold, pooled over all folds and horizons",
        "reported": [
            "coverage",
            "Wilson 95% interval",
            "mean width",
            "Winkler score by regime and by horizon",
        ],
        "gates": "coverage in [0.72, 0.88]; Wilson 95% interval contains 0.80; mean width at most 1.10x the current band's",
    },
    "point_metrics": {
        "primary": "mean absolute error, paired by fold",
        "reported": ["MAE", "direction accuracy", "error by hours to the fix (E2)"],
    },
    "test": {
        "kind": "one-sided Diebold-Mariano on the paired loss differential with a Newey-West (Bartlett) HAC variance, "
        "lag floor(4 x (n/100)^(2/9)), Harvey-Leybourne-Newbold small-sample correction, Student t with n-1 df",
        "alternative": "the challenger's loss is lower than the baseline's",
    },
    "family": {
        "control": "Benjamini-Hochberg at q = 0.05 over exactly these confirmatory tests",
        "tests": [
            "R1: E3 vs current (Winkler)",
            "R2: E5 vs current (Winkler)",
            "R3: B1 vs current (Winkler)",
            "P1: E1 vs P3 (MAE)",
            "P2: E1 vs hold (MAE)",
            "P3: E2 vs P3 (MAE)",
            "P4: E2 vs hold (MAE)",
            "P5: E4 vs E1 (MAE)",
        ],
        "m": 8,
        "exploratory": "E6; every by-regime and by-horizon table; E3 vs E5; anything not listed above. Reported, never promoted on.",
    },
    "shadow_entry": "a variant starts forward shadow only if its family test is rejected by BH at q = 0.05 AND, for ranges, the "
    "three gates hold; otherwise it is reported and dropped",
    "promotion": "ranges: ADR 079 as amended (at least 15 paired forward days, its own registration instant); "
    "points: rule v7 against P3. Demotion protections from day one. Each promotion is announced in the daily summary with measured numbers.",
    "no_changes": "no number here changes after the first experiment result exists; later work needs a dated amendment made before the data it could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# Earlier registrations, kept so the log in the ADR is checkable. Both predate any scoring.
SUPERSEDED_SHA256 = (
    "ca2b74b05c414f6161e1ef8116af5176437d9fbbe4388db80f9920d5f48ca6ec",  # draft: sigma formulas open
    "21f5ab01881c9d27a6276d700ce26910fd1beb1c2bc3a16b38ddfbd8bb5a276e",  # amendment 1: sigma formulas fixed
    "74bf4872f384e6f50fbeea9d3f6fc58859768bb8c9c834e6dd1e1772e249086f",  # amendment 2: intraday arm
)
RULE_SHA256 = "6c0f70fa212194b82706fd5bb188d6b27f8963b0b476bb422c67d81de93ffed0"


def benjamini_hochberg(pvalues: list[float], q: float = 0.05) -> list[bool]:
    """Benjamini-Hochberg step-up: True where the hypothesis is rejected at false-discovery rate q."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    cutoff = -1
    for rank, i in enumerate(order, start=1):
        if pvalues[i] <= q * rank / m:
            cutoff = rank
    rejected = [False] * m
    for rank, i in enumerate(order, start=1):
        if rank <= cutoff:
            rejected[i] = True
    return rejected
