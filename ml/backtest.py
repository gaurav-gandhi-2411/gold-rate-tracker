"""Walk-forward backtest at h=5 of the naive flat-hold (the no-change forecast).

The Chronos-Bolt-Tiny arm was retired on 2026-12-18 (ADR 084): at h=5 it was less accurate than
this baseline over 306 folds. The file it wrote is now naive-only.

Usage (from repo root):
    python -m ml.backtest --run      # run backtest, write data/backtest.json
    python -m ml.backtest --report   # print headline from data/backtest.json

Walk-forward protocol (expanding window, no leakage):
  - Minimum context: 8 rows (_MIN_CONTEXT_DAYS, the fold boundaries the research code pairs on).
  - Step: 1 day forward per fold.
  - Horizon: h=1..5 calendar days.
  - Fold included only when all 5 actuals exist.
  - Naive baseline: flat hold at context's last value for all 5 steps.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from ml.data_sanity import sanitize_ibja
from ml.known_at import ibja_known_at
from ml.leak_guard import KnownInput, assert_known_before
from ml.metrics import compute_mae_per_horizon

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
IBJA_PARQUET = DATA_DIR / "ibja_rates.parquet"
BACKTEST_JSON = DATA_DIR / "backtest.json"

_HORIZON = 5
# First fold's context length. Was imported from ml.chronos_forecast (the model's own minimum);
# the value is kept, not re-derived, so every fold boundary and the published fold count stay put.
_MIN_CONTEXT_DAYS = 8
# ml/inference.py builds its conformal band from the last 30 folds' absolute flat-hold errors at the
# 80th percentile. The scores-only file carries those aggregates instead of the folds' levels; inference
# checks both numbers match its own before using them (else it falls back to folds, then to None).
CONFORMAL_FOLDS = 30
CONFORMAL_PCT = 80
# What the file's model_version names now that Chronos is gone (ADR 084): the no-change forecast,
# the same label forecast.json uses for its headline.
MODEL_VERSION = "naive_flat_hold"
# Top-level fields of a pre-ADR-084 result that were scored against Chronos's forecast (their names
# do not all say so), dropped when such a result is converted.
_DROPPED = frozenset(
    {
        "pi_coverage_80_per_h",
        "pi_coverage_80_5d_avg",
        "decision_acc",
        "peak_timing_err_days_median",
        "paired_diff_median",
        "wilcoxon_signed_rank_p",
    }
)
logger = logging.getLogger(__name__)


def load_ibja_series(parquet_path: Path = IBJA_PARQUET) -> pd.Series:
    """Load IBJA-916-PM daily series as INR/g, sorted ascending, non-null."""
    df = sanitize_ibja(pd.read_parquet(parquet_path))
    df = df.sort_values("date").dropna(subset=["pm_916"])
    return df.set_index("date")["pm_916"] / 10.0


def _assert_context_known(context: pd.Series, actuals_slice: pd.Series) -> None:
    """ADR 061: every context value (an IBJA PM, known at its publication) must be known
    strictly before the first actual is published -- the latest moment a forecast of the
    window can be issued. Public availability, not fetched_at: the series is a historical
    replay of IBJA's published record (ml.known_at docstring)."""
    moment = ibja_known_at(actuals_slice.index[0], "pm")
    inputs = [KnownInput(f"pm@{d}", "ibja_pm", ibja_known_at(d, "pm")) for d in context.index]
    assert_known_before(moment, inputs, context=f"backtest fold ending {context.index[-1]}")


def yield_folds(
    ibja_series: pd.Series,
    horizon: int = _HORIZON,
    min_context: int = _MIN_CONTEXT_DAYS,
):
    """Yield (context, actuals) fold pairs using the canonical walk-forward split.

    Same fold boundaries as run_backtest() — use for paired-fold experiments
    (Wilcoxon requires identical fold indices across variants).

    Yields
    ------
    context : pd.Series — rows strictly before the forecast window.
    actuals : list[float] — the next ``horizon`` actual values.
    """
    n = len(ibja_series)
    for context_end_idx in range(min_context - 1, n - horizon):
        context = ibja_series.iloc[: context_end_idx + 1]
        actuals_slice = ibja_series.iloc[context_end_idx + 1 : context_end_idx + 1 + horizon]
        if len(actuals_slice) < horizon:
            break
        assert context.index[-1] < actuals_slice.index[0], (
            f"leakage: context ends {context.index[-1]}, actuals start {actuals_slice.index[0]}"
        )
        _assert_context_known(context, actuals_slice)
        yield context, actuals_slice.values.tolist()


def run_backtest(
    ibja_series: pd.Series,
    horizon: int = _HORIZON,
    min_context: int = _MIN_CONTEXT_DAYS,
) -> dict:
    """Execute the naive flat-hold walk-forward backtest. Returns result dict; caller writes it.

    No leakage: each fold's context window strictly precedes its actuals window.

    Parameters
    ----------
    ibja_series : date-indexed daily Series, values in INR/g.
    horizon     : forecast steps per fold (default 5).
    min_context : minimum rows required for first fold context (default 8).
    """
    n = len(ibja_series)
    folds: list[dict] = []

    for context, actuals in yield_folds(ibja_series, horizon=horizon, min_context=min_context):
        context_last = float(context.iloc[-1])
        naive = [context_last] * horizon
        mae_naive_per_h = [round(abs(naive[h] - actuals[h]), 2) for h in range(horizon)]
        folds.append(
            {
                "fold_id": len(folds),
                "context_end_date": str(context.index[-1]),
                "context_size": len(context),
                "actuals": [round(v, 2) for v in actuals],
                "naive": [round(v, 2) for v in naive],
                "mae_naive_per_h": mae_naive_per_h,
                "sub_30_context": len(context) < 30,
            }
        )

    if not folds:
        raise RuntimeError(
            f"No valid backtest folds — need at least {min_context + horizon} IBJA rows, got {n}."
        )

    # --- Aggregate ---
    actuals_m = np.array([f["actuals"] for f in folds])  # (n_folds, horizon)
    naive_m = np.array([f["naive"] for f in folds])  # (n_folds, horizon)
    mae_naive_ph = compute_mae_per_horizon(actuals_m, naive_m)
    mae_5d_avg_naive = float(np.mean(mae_naive_ph))
    n_folds = len(folds)

    return {
        "backtest_run_at": pd.Timestamp.utcnow().isoformat(),
        "n_folds": n_folds,
        "n_folds_sub_30_context": int(np.sum([f["sub_30_context"] for f in folds])),
        "horizon": horizon,
        "model_version": MODEL_VERSION,
        "mae_5d_avg_naive": round(mae_5d_avg_naive, 2),
        "mae_naive_per_h": [round(v, 2) for v in mae_naive_ph],
        "dir_acc_5d_naive": 0.5,
        "insufficient_evidence": n_folds < 6,
        "folds": folds,
    }


def scores_only(result: dict) -> dict:
    """The publishable form of a backtest result: scores, no price levels (ADR 060, 2026-10-09).

    The folds of ``run_backtest`` carry the raw IBJA series (``actuals``) and the context's last value
    (``naive``), and a flat-hold error per fold is a day-over-day change of that series, so none of
    them are published. What is kept: per fold the flat-hold mean absolute error (``mae_naive_5d``),
    plus the recent flat-hold error aggregates the conformal band needs (``naive_error_recent``: 80th
    percentile and mean over the last 30 folds, per horizon). Since ADR 084 (2026-12-18) there are no
    Chronos fields: a result that still carries them (an older run) has them dropped. Idempotent: an
    already scores-only result is returned unchanged.
    """
    if result.get("schema") == "scores_only_v1":
        return result
    folds = result["folds"]
    recent = [
        f for f in folds[-CONFORMAL_FOLDS:] if len(f["actuals"]) >= 5 and len(f["naive"]) >= 5
    ]
    err = np.abs(np.array([f["actuals"] for f in recent]) - np.array([f["naive"] for f in recent]))
    h = err.shape[1] if len(recent) else 0
    out = {
        k: v for k, v in result.items() if k != "folds" and "chronos" not in k and k not in _DROPPED
    }
    out["schema"] = "scores_only_v1"
    if "model_version" in out:  # an older run names the Chronos checkpoint here
        out["model_version"] = MODEL_VERSION
    out["naive_error_recent"] = {
        "folds_window": CONFORMAL_FOLDS,
        "pct": CONFORMAL_PCT,
        "n": len(recent),
        "p_by_h": [round(float(np.percentile(err[:, i], CONFORMAL_PCT)), 1) for i in range(h)],
        "mean_by_h": [round(float(np.mean(err[:, i])), 1) for i in range(h)],
    }
    out["folds"] = [
        {
            "fold_id": f["fold_id"],
            "context_end_date": f["context_end_date"],
            "context_size": f["context_size"],
            "sub_30_context": f["sub_30_context"],
            "mae_naive_5d": round(float(np.mean(f["mae_naive_per_h"])), 2),
        }
        for f in folds
    ]
    return out


def _print_report(result: dict) -> None:
    n = result["n_folds"]
    mn = result["mae_5d_avg_naive"]
    mph_n = result["mae_naive_per_h"]
    insuf = result.get("insufficient_evidence", False)

    print(f"\nNaive flat-hold (h=5 walk-forward, n folds = {n}):")
    print(f"  MAE 5d avg:  Rs.{mn:.1f}")
    h_str = "  ".join(f"h{i + 1}=Rs.{mph_n[i]:.0f}" for i in range(len(mph_n)))
    print(f"  Per-horizon: {h_str}")
    if insuf:
        print(f"  NOTE: n={n} folds — insufficient_evidence: true (sub-30 context)")
    print()


def p3_past_errors() -> dict | None:
    """P3's daily error and range hit for the past-days chart, or None when its record or the
    calibration slope cannot be read (the chart then hides itself; it never falls back to a
    different model)."""
    from ml import nextfix, published_record

    try:
        cal = json.loads((DATA_DIR / "calibration.json").read_text())
        now, hist = float(cal["slope"]), cal.get("slope_history") or []
        folds = nextfix.load_oos(nextfix.P3_OOS_PATH)
        seen = published_record.live_series(folds, published_record.load(nextfix.P3_OOS_PATH))
        return nextfix.past_error_series(
            folds, lambda day: nextfix.slope_on(hist, day, now), seen=seen
        )
    except Exception as exc:  # fail closed: no series rather than a wrong one
        logger.warning("p3 past-error series unavailable: %s", exc)
        return None


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Walk-forward h=5 backtest (naive flat-hold)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true", help="Run backtest, write data/backtest.json")
    group.add_argument(
        "--report", action="store_true", help="Print headline from data/backtest.json"
    )
    group.add_argument(
        "--to-scores-only",
        action="store_true",
        help="Rewrite data/backtest.json without price levels (one-off conversion; idempotent)",
    )
    args = parser.parse_args()

    if args.report:
        if not BACKTEST_JSON.exists():
            print("data/backtest.json not found — run --run first.")
            raise SystemExit(1)
        result = json.loads(BACKTEST_JSON.read_text())
        _print_report(result)
        raise SystemExit(0)

    if args.to_scores_only:
        BACKTEST_JSON.write_text(
            json.dumps(scores_only(json.loads(BACKTEST_JSON.read_text())), indent=2) + "\n"
        )
        print(f"Rewrote {BACKTEST_JSON} as scores only.")
        raise SystemExit(0)

    # --run path
    if not IBJA_PARQUET.exists():
        print(f"IBJA parquet not found at {IBJA_PARQUET}")
        raise SystemExit(1)

    ibja_series = load_ibja_series()
    n = len(ibja_series)
    print(f"IBJA series: {n} rows  ({ibja_series.index[0]} to {ibja_series.index[-1]})")

    result = run_backtest(ibja_series)
    _print_report(result)

    DATA_DIR.mkdir(exist_ok=True)
    out = scores_only(result)
    series = p3_past_errors()
    if series is not None:
        out["p3_past_errors"] = series  # the page's "test on past days" chart (item 3)
    BACKTEST_JSON.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Backtest written to {BACKTEST_JSON} ({result['n_folds']} folds).")


if __name__ == "__main__":
    main()
