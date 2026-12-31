"""Writes tests/fixtures/site_data/*.json: the site's data/ files for the JS tests, with INVENTED values.

Bots rewrite the real data/ files every few hours, so a test that read them could go red with no code change.
These have the real files' keys and shapes (so the page renders every section) and made-up numbers: a
22K rate around 10000 per gram from a seeded walk (seed 42), a silver rate around 100000 per kg, round
errors and counts. Nothing here is copied or scaled from a real rate. Run it from the repo root:

    python tests/fixtures/make_site_data.py

Every date and time is relative to ANCHOR, the fixture's "now"; tests/helpers/site_data.js moves them to the
real now when it serves them. Files the page never gets (markup_today, next_day_range_shadow,
weekly_range_shadow_log: encrypted raw records, ADR 060) have no fixture, so they stay a 404.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent / "site_data"
ANCHOR = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)  # a Monday, 17:30 India time
DAYS = 150  # 22K history length: long enough for the chart's longest range the tests use
SOURCE = "https://www.tanishq.co.in/gold-rate.html?lang=en_IN"
TODAY = ANCHOR.date().isoformat()


def z(t: datetime) -> str:
    """A UTC time as the scraper writes it (milliseconds, Z)."""
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def plus(t: datetime) -> str:
    """A UTC time as the Python pipeline writes it (+00:00)."""
    return t.isoformat()


def day(back: int) -> str:
    """The date `back` business days before ANCHOR. Every date-only string here is a weekday: the IBJA fixes
    are, the silver page refuses a weekend row, and site_data.js moves dates by whole business days."""
    d = ANCHOR.date()
    while back > 0:
        d -= timedelta(days=1)
        back -= d.weekday() < 5
    return d.isoformat()


def price_rows(rng: random.Random) -> list[dict]:
    """Two readings a day, ending at ANCHOR, on a walk that starts at 10000 and moves by up to 40."""
    rows, level = [], 10000
    for n in range(DAYS * 2):
        t = ANCHOR - timedelta(hours=12 * (DAYS * 2 - 1 - n))
        level += rng.randint(-40, 40) if n % 2 == 0 else 0  # one move a day
        r22 = level
        rows.append(
            {
                "timestamp": z(t),
                "22k": r22,
                "24k": round(r22 * 24 / 22),
                "18k": round(r22 * 18 / 22),
                "source": SOURCE,
            }
        )
    return rows


def window(back: int) -> dict:
    return {
        "n_obs": 5, "t0_date": day(back), "t1_date": TODAY, "delta_pct_ibja": -1.0,
        "delta_pct_gold_usd": -2.0, "delta_pct_usdinr": 1.0, "delta_pct_premium": 0.0,
        "total_move_rs_per_g": -100.0, "gold_usd_contrib_rs_per_g": -200.0,
        "usdinr_contrib_rs_per_g": 100.0, "premium_contrib_rs_per_g": 0.0, "premium_share_pct": 0.0,
        "attribution_valid": True, "attribution_valid_reason": "clean: premium share within threshold",
    }  # fmt: skip


def forecast(now22: int) -> dict:
    lo, hi, pred = now22 - 180, now22 + 180, now22 + 20
    track = {
        "n": 200, "n_forward": 50, "first_d0": day(400), "last_d0": day(1), "mae_model": 100.0,
        "mae_flat": 110.0, "mae_change_pct": -9.1, "mae_change_ci95": [-15.0, -3.0], "dm_p": 0.1,
        "wilcoxon_p": 0.1, "direction_accuracy": 0.6, "direction_accuracy_ci95": [0.5, 0.7],
        "always_up_accuracy": 0.45, "direction_p_value": 0.01, "direction_ece": 0.05,
        "direction_gate_ship": True, "direction_gate_reason": "invented fixture reason",
        "timing_gate_ship": False, "range_coverage": 0.8, "range_coverage_ci95": [0.7, 0.9],
        "range_n": 180, "range_mean_width_ibja": 360.0,
    }  # fmt: skip
    win = {"n": 200, "ready": True, "first_d0": day(400), "last_d0": day(1), "range_coverage": 0.8,
           "range_coverage_ci95": [0.7, 0.9], "range_mean_width": 360.0}  # fmt: skip
    vol = {
        "half_width": 700, "half_width_raw": 700.0, "method": "degraded_static", "window_days": 20,
        "contiguous_days": 5, "is_floored": False, "is_degraded": True, "floor_fraction": 0.5,
        "static_pi_half": 700.0, "baseline_half_width": 700, "regime": "normal", "typical_move_5d": 150,
        "typical_move_pairs": 20, "typical_move_window_days": 30,
    }  # fmt: skip
    scraped = ANCHOR - timedelta(minutes=0)
    return {
        "predicted_at": plus(ANCHOR), "target_window": "5d",
        "headline": {
            "method": "hourly_pass_through_pm_to_am", "predicted_22k": pred, "lower": lo, "upper": hi,
            "conformal_pi_half": 250.0, "naive_mae_recent_30": 150.0, "vol_context": vol,
        },
        "driver_context": {
            "computed_at": plus(ANCHOR), "macro_staleness_days": 0.0, "macro_fresh": True,
            "premium_threshold_pct": 15.0,
            "timing_convention": "IBJA fix (PM 17:00 IST, else AM 12:00 IST), invented fixture text",
            "windows": {"7d": window(5), "30d": window(22)},
            "driver_state": {"usd_inr_now": 90.0, "gold_usd_now": 3000.0, "usd_inr_30d_pct_change": 1.0,
                            "gold_usd_30d_pct_change": -2.0},
            "alignment": "intraday_at_fix",
        },
        "real_readings_count": DAYS * 2, "current_22k": now22, "scraped_at": z(scraped),
        "price_source": "tanishq_scrape", "est_low": None, "est_high": None, "ibja_asof": None,
        "fusion_sources": None, "band_method": None, "nominal_coverage": None, "freshness_stratum": None,
        "residual_quantile_source": None, "band_half_width": None, "band_unavailable_reason": None,
        "model_fallback": False, "predicted_22k": pred, "lower": lo, "upper": hi,
        "target_time": plus(datetime(2026, 12, 29, tzinfo=UTC)), "model_status": "nextfix_headline",
        "model_version": "hourly_pass_through_pm_to_am", "warmup": False,
        "next_fix": {
            "active": True, "reason": None, "track_record": track,
            "demotion": {"demoted": False, "since": None, "reasons": [], "rules_breaching_now": [],
                         "checked": True,
                         "live_monitor": {"checked": True, "rule_sha256": "0" * 64, "n_live": 50,
                                          "error_breach": False, "coverage_n_live": 50, "coverage_live": 0.8,
                                          "coverage_e_value": 0.5, "coverage_alert": False}},
            "leak_guard": {"checked": True, "n_inputs": 3, "violations": []},
            "champion": {"id": "p3", "since": None, "promoted_now": False, "unreadable": False,
                         "pinned": False, "fallback": None, "effective_id": None, "history_len": 0,
                         "last_change": None},
            "windows": {"am_to_pm": win, "pm_to_am": win},
            "mode": "after_afternoon_rate", "model_version": "hourly_pass_through_pm_to_am", "base_kind": "pm",
            "base_date": TODAY, "base_ibja": float(now22), "predicted_ibja": float(pred), "target_kind": "am",
            "range_record": {"coverage": None, "n": None}, "predicted_22k": pred, "lower": lo, "upper": hi,
            "hourly_live": {"window": "after_afternoon_rate", "demoted": False, "since": None, "reasons": [],
                            "checked": True, "n_live": 8, "coverage_n_live": 8, "coverage_live": 1.0,
                            "error_breach": False, "coverage_alert": False, "live": True, "beta": 0.5,
                            "g_now_bar_end": z(ANCHOR - timedelta(minutes=30))},
            "direction": {"show": False, "side": "unclear", "probability": None},
        },
    }  # fmt: skip


def wait_or_buy() -> dict:
    def horizon(n: int) -> dict:
        wilson = [0.45, 0.6]
        return {
            "prob": {
                "n": 250, "p_hat": 0.5, "naive_wilson_95": wilson, "effective_n": 250.0,
                "effective_n_wilson_95": wilson, "non_overlap_n": 250, "non_overlap_stride": 1,
                "non_overlap_wilson_95": wilson, "dm_stat": 1.0, "p_value_two_sided": 0.3,
                "mean_diff": 0.0, "gamma_0": 0.25, "long_run_var": 0.25, "about_equally_likely": True,
                "times_out_of_10": 5,
            },
            "range": {"scale": 1.0, "lo_rs": -1000.0, "hi_rs": 1000.0, "x_rs": 1000.0, "n_cal": 250},
            "volatility": {"realized_vol_20d": 0.01, "percentile": 0.5, "category": "typical"},
            "sentence": f"Waiting {n} day{'s' if n > 1 else ''}: prices are about equally likely to go up or down."
                        " This week they are moving about as usual: up to about \u20b91000/g either way.",
        }  # fmt: skip

    return {
        "as_of": day(1),
        "generated_at_utc": plus(ANCHOR - timedelta(hours=4)),
        "git_sha": "0" * 40,
        "horizons": {"1": horizon(1), "2": horizon(2), "7": horizon(7)},
    }


def backtest(rng: random.Random) -> dict:
    folds = [
        {"fold_id": i, "context_end_date": day(80 - i), "context_size": 8 + i, "sub_30_context": i < 22,
         "mae_naive_5d": 100.0 + rng.randint(0, 100)}
        for i in range(60)
    ]  # fmt: skip
    rows = [
        {"day": day(30 - i), "err": float(50 + rng.randint(0, 150)), "in_range": i % 4 != 0, "retro": False}
        for i in range(30)
    ]  # fmt: skip
    return {
        "backtest_run_at": plus(ANCHOR - timedelta(days=1)), "n_folds": len(folds),
        "n_folds_sub_30_context": 22, "horizon": 5, "model_version": "naive_flat_hold",
        "mae_5d_avg_naive": 200.0, "mae_naive_per_h": [100.0, 150.0, 200.0, 250.0, 300.0],
        "dir_acc_5d_naive": 0.5, "insufficient_evidence": False, "schema": "scores_only_v1",
        "naive_error_recent": {"folds_window": 30, "pct": 80, "n": 30, "p_by_h": [250.0] * 5,
                               "mean_by_h": [150.0] * 5},
        "folds": folds,
        "p3_past_errors": {"schema": "p3_past_errors_v1", "model_version": "nextfix_p3_v1", "n": 30,
                           "n_in_range": 22, "n_retro": 0, "mean_abs_err": 120.0, "rows": rows},
    }  # fmt: skip


def drift(rng: random.Random) -> list[dict]:
    rows = []
    for i in range(30):
        t = ANCHOR - timedelta(hours=6 * (29 - i))
        rows.append(
            {"ts": plus(t), "target_time": plus(datetime(2026, 12, 29, tzinfo=UTC) - timedelta(days=(29 - i) // 4)),
             "actual_ts": z(t - timedelta(minutes=5)), "residual": float(rng.randint(-100, 100)),
             "model_version": "hourly_pass_through_pm_to_am", "baseline_mae": 200.0}
        )  # fmt: skip
    return rows


def band_coverage() -> dict:
    def pooled(n_in: int) -> dict:
        return {"n": 180, "n_in_band": n_in, "coverage": round(n_in / 180, 4), "wilson_ci_low": 0.7,
                "wilson_ci_high": 0.85, "p_vs_nominal": 0.3}  # fmt: skip

    def stratum(n: int) -> dict:
        one = {"n": n, "n_in_band": round(n * 0.8), "coverage": 0.8, "wilson_ci_low": 0.7,
               "wilson_ci_high": 0.87, "p_vs_nominal": 0.9}  # fmt: skip
        return {**one, "production": one, "stratified": one, "mean_half_width_production": 70.0,
                "mean_half_width_stratified": 70.0}  # fmt: skip

    return {
        "schema_version": 1, "generated_at_utc": plus(ANCHOR - timedelta(days=1)),
        "band_source": "invented fixture band source", "nominal_pct": 80, "coverage": 0.8, "n": 180,
        "n_in_band": 144, "wilson_ci_low": 0.7, "wilson_ci_high": 0.85, "resolvable_at_n": False,
        "note": "Invented fixture note: a walk-forward re-score of the displayed band.",
        "stratified_shadow": {
            "status": "shadow: invented fixture status", "n": 180, "pooled_production": pooled(144),
            "pooled_stratified": pooled(150), "strata": {"same_day": stratum(120), "carry_forward": stratum(60)},
            "carry_forward_fallback_days": 0,
        },
    }  # fmt: skip


def long_history() -> dict:
    months = [(2025 + (m // 12), m % 12 + 1) for m in range(0, 17)]  # 2025-01 .. 2026-05
    samples = [
        {"month": f"{y}-{m:02d}", "timestamp": f"{y}-{m:02d}-15T11:30:00.000Z", "22k": 7000 + 100 * i, "n": 10,
         "min": 6900 + 100 * i, "max": 7100 + 100 * i}
        for i, (y, m) in enumerate(months)
    ]  # fmt: skip
    return {
        "source": "invented fixture", "method": "One dot per calendar month (invented fixture rows).",
        "first_month": samples[0]["month"], "last_month": samples[-1]["month"], "months_total": len(samples),
        "months_with_data": len(samples), "months_without_data": [], "source_rows_used": 170,
        "samples": samples,
    }  # fmt: skip


def silver(rng: random.Random) -> tuple[dict, dict, dict]:
    level, rows = 100000, []
    for back in range(80, -1, -1):
        level += rng.randint(-500, 500)
        rows.append([day(back), level])
    src = "IBJA, ibjarates.com, silver 999, without GST"
    rate = {"schema": 1, "source": src, "date": TODAY, "fix": "pm", "per_kg": level,
            "change": {"per_kg": level - rows[-2][1], "since": day(1), "since_fix": "pm"}}  # fmt: skip
    history = {"schema": 1, "source": src, "fix": "pm", "unit": "INR per kg", "rows": rows}
    movers = {"schema": 1, "from": day(22), "to": TODAY, "ibja_pct": -3.0, "silver_usd_pct": -4.0,
              "usd_inr_pct": 1.0}  # fmt: skip
    return rate, history, movers


def main() -> None:
    rng = random.Random(42)
    prices = price_rows(rng)
    ibja = [{"timestamp": f"{day(back)}T11:30:00.000Z", "22k": prices[-1 - 2 * back]["22k"] - 20}
            for back in range(120, -1, -1)]  # fmt: skip
    rate, history, movers = silver(rng)
    files = {
        "prices": prices, "ibja_derived_prices": ibja, "forecast": forecast(prices[-1]["22k"]),
        "wait_or_buy_today": wait_or_buy(), "backtest": backtest(rng), "drift_metrics": drift(rng),
        "calibration_band_coverage": band_coverage(), "long_history_monthly": long_history(),
        "silver_rate": rate, "silver_history": history, "silver_movers": movers,
        "cadence_metrics": {
            "window_days": 7, "n": 90, "median_gap_hours": 1.5, "p90_gap_hours": 3.0, "as_of": plus(ANCHOR),
            "price_checks": {"window_days": 7, "readings": 25, "n": 24, "median_gap_hours": 4.0,
                             "longest_gap_hours": 6.0, "open_gap_hours": 3.0, "as_of": plus(ANCHOR),
                             "source": "invented fixture"},
            "schema_version": 2, "generated_at_utc": plus(ANCHOR),
        },
        "coverage_metrics": {
            "schema_version": 2, "generated_at_utc": plus(ANCHOR - timedelta(days=1)),
            "band_source": "invented fixture band source", "nominal_pct": 80, "coverage": 0.8, "n": 150,
            "n_in_band": 120, "wilson_ci_low": 0.7, "wilson_ci_high": 0.85, "resolvable_at_n": False,
            "min_decision_date": day(150), "note": "Invented fixture note.",
        },
        "event_watch_today": {"generated_at_utc": plus(ANCHOR), "run_date": TODAY, "window_days": 14,
                              "surfaced_types": [], "upcoming_events": []},
        "_anchor": {"anchor_utc": z(ANCHOR), "note": "the fixture's now; site_data.js moves it to the real now"},
    }  # fmt: skip
    OUT.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        # One row per line for a list file (prices): small to review, and a changed row shows in a diff.
        text = (
            "[\n" + ",\n".join(json.dumps(r) for r in body) + "\n]"
            if isinstance(body, list)
            else json.dumps(body, indent=1)
        )
        (OUT / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files to {OUT}")


if __name__ == "__main__":
    main()
