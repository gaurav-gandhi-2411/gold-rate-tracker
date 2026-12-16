"""
inference.py — Naive flat-hold headline forecast + Chronos directional companion.

Production design per ADR 012, ADR 014, and ADR 022:
  - Headline forecast: naive flat-hold (predicted = current 22K price).
  - Confidence interval: 80th-percentile of the last 30 folds' naive h=1 (next
    trading day) errors — matches the horizon ml.metrics.compute_band_coverage
    actually measures against (see ADR 022). A separate h=5 reference (same
    percentile, horizon_idx=4) floors ml.volatility's dynamic 5-day estimate —
    that estimate is a genuinely different, still-5-day quantity.
  - Chronos directional companion: read from chronos_probe.json (written by the
    Chronos probe step). NOT called directly — single source of Chronos data.

Reads:
    data/prices.json        → current 22K price and scraped_at timestamp
    data/backtest.json      → last-30-fold naive h=5 errors for conformal PI
    data/chronos_probe.json → Chronos directional signal
    data/calibration.json   → IBJA→Tanishq calibration (optional, valid=false until
                              30 IBJA-Tanishq overlap pairs accumulate)

Writes:
    data/forecast.json      → new two-block schema (headline + chronos_companion)
                              with top-level aliases for PWA backward compat

Usage:
    python -m ml.inference
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from ml.calibration import NOMINAL_COVERAGE_PCT
from ml.data_sanity import sanitize_ibja
from ml.drivers import compute_driver_attribution
from ml.notifications import NotificationState
from ml.volatility import compute_vol_context

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

logger = logging.getLogger(__name__)

# 80th percentile — matches the conformal PI percentile used in the legacy LightGBM path.
_CONFORMAL_PCT: int = 80
# Number of recent backtest folds used for conformal PI and naive_mae_recent computation.
_CONFORMAL_FOLDS: int = 30
# Minimum valid fold errors required for a reliable 80th-percentile estimate.
# Below this threshold the PI estimate has too much variance to be useful; the
# caller writes model_status="insufficient_backtest_history" instead of a fake band.
_MIN_CONFORMAL_FOLDS: int = 30
# Staleness threshold shared with app.js banner (hours). Change in ONE place only.
# Per ADR 025: this now gates Tanishq *enrichment* — how fresh a successful scrape
# must be to override the IBJA-primary display with a confirmed retail reading.
# Tanishq being older than this (now the expected steady state under its sustained
# Cloudflare block, not an error) simply means no enrichment this cycle.
_STALE_THRESHOLD_H: int = 8
# Generous backstop (calendar days) on how old the last IBJA reading may be before
# the primary display gives up entirely and falls through to the last-confirmed-
# Tanishq-price state. Per ADR 025, IBJA is now the PRIMARY source (not an
# occasional fallback), so this is deliberately loose — it should essentially
# never bind in practice (IBJA publishes ~5x/week) and exists only as a defensive
# ceiling against showing an absurdly old number as current. Weekend/holiday
# carry-forward (a few days old) is expected and handled by business-day-aware
# alerting (ml.ibja.compute_ibja_gap_business_days), not by this constant.
_IBJA_DISPLAY_MAX_AGE_DAYS: int = 14
# IBJA publishes pm_916 ~17:00 IST = 11:30 UTC on each trading day.
_IBJA_PUBLISH_UTC: tuple[int, int] = (11, 30)
# ...and am_916 ~12:00 IST = 06:30 UTC (ml.known_at.IBJA_AM). Used when it is newer than the
# latest PM (2026-09-28): on 81 days with a Tanishq reading between the two fixes, today's AM
# estimated Tanishq with mean abs error Rs.60.5/g vs Rs.151.6/g for the previous day's PM
# (AM closer on 61/81, paired one-sided Wilcoxon p=3.7e-7; both arms with the same calibration).
_IBJA_AM_PUBLISH_UTC: tuple[int, int] = (6, 30)
# ADR 059 (G1b): a fresh Tanishq reading is shown as the confirmed retail price only
# if it sits within this fraction of the same cycle's IBJA-calibrated estimate.
# Measured 2026-09-25 over all 712 prices.json readings vs the then-current
# calibration: |deviation| p50 0.24%, max 9.53% (2026-04-16, before a premium-regime
# shift) -- so 12% trips on none of the recorded history. It exists to catch a gross
# mis-scrape (wrong page, cached months-old figure) that still passes the scraper's
# range/karat-ratio checks, not ordinary premium drift.
_TANISHQ_IBJA_MAX_DEVIATION: float = 0.12
# ADR 059 (G1b): tier 3 names retailers on the page (bannerFusion). A reading whose
# own observed_at is older than this is not "their rate today" and is dropped rather
# than shown. Kalyan's board carries its own updated_time; GRT's observed_at is the
# fetch time (the page has no timestamp), so this binds on Kalyan/Malabar only.
_FUSION_MAX_AGE_H: float = 36.0


class RetailerDisabledNoSourceError(RuntimeError):
    """Tanishq is switched off (config/retailers.json) and IBJA-calibrated and the
    fusion tier both failed this cycle. The last-resort tier would display the last
    Tanishq reading, which a takedown forbids -- fail loudly instead, so the workflow
    step fails and the site keeps its previous (non-Tanishq) forecast.json."""


class NonPositiveForecastError(RuntimeError):
    """A price in the forecast about to be written is <= 0 (or not a number). Raised before the
    write so the previous forecast.json stays in place and the workflow step fails: a bad run must
    never publish Rs.0."""


def _assert_positive_forecast(**values: float | int | None) -> None:
    """Raise NonPositiveForecastError unless every given (non-None) value is finite and > 0."""
    bad = {
        k: v
        for k, v in values.items()
        if v is not None and not (np.isfinite(float(v)) and float(v) > 0)
    }
    if bad:
        raise NonPositiveForecastError(
            f"refusing to write forecast.json with non-positive value(s) {bad}; "
            "previous forecast.json left unchanged"
        )


def _load_json(path: Path) -> dict | list | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _compute_conformal_pi(backtest: dict, horizon_idx: int = 4) -> tuple[float, float] | None:
    """80th-percentile conformal PI from the last 30 folds' naive absolute errors at
    a given horizon step.

    horizon_idx indexes into each fold's actuals/naive arrays (0 = next trading day
    (h=1), 4 = 5th day out (h=5)). Defaults to 4 (h=5) for backward compatibility with
    the vol-context floor reference (see main()); the displayed band (headline.lower/
    upper) is calibrated at horizon_idx=0 (h=1) — the horizon actually measured by
    ml.metrics.compute_band_coverage, so the band and its coverage claim agree.

    Returns (conformal_pi_half, naive_mae_recent_30), or None when fewer than
    _MIN_CONFORMAL_FOLDS valid fold errors are available.  None signals the caller
    to write model_status='insufficient_backtest_history' rather than a fabricated PI.
    """
    # Scores-only backtest.json (2026-10-09, ADR 060) carries these aggregates instead of the folds' price
    # levels; used only when its window and percentile are exactly this module's, else fall back to folds.
    agg = backtest.get("naive_error_recent")
    if (
        isinstance(agg, dict)
        and agg.get("folds_window") == _CONFORMAL_FOLDS
        and agg.get("pct") == _CONFORMAL_PCT
        and isinstance(agg.get("n"), int)
        and agg["n"] >= _MIN_CONFORMAL_FOLDS
        and 0 <= horizon_idx < len(agg.get("p_by_h", []))
        and horizon_idx < len(agg.get("mean_by_h", []))
    ):
        return float(agg["p_by_h"][horizon_idx]), float(agg["mean_by_h"][horizon_idx])

    folds: list[dict] = backtest.get("folds", [])
    recent = folds[-_CONFORMAL_FOLDS:]

    errors: list[float] = []
    for fold in recent:
        actuals = fold.get("actuals", [])
        naive = fold.get("naive", [])
        if len(actuals) >= 5 and len(naive) >= 5:
            errors.append(abs(actuals[horizon_idx] - naive[horizon_idx]))

    if len(errors) < _MIN_CONFORMAL_FOLDS:
        return None

    arr = np.array(errors)
    return round(float(np.percentile(arr, _CONFORMAL_PCT)), 1), round(float(np.mean(arr)), 1)


def _build_chronos_companion(
    probe: dict,
    backtest: dict,
    calibration: dict,
    notification_state: NotificationState | None = None,
) -> dict:
    """Build the chronos_companion block from probe + backtest + calibration.

    Applies IBJA->Tanishq calibration to horizon arrays when calibration.valid is True
    and the probe succeeded. Calibration is refitted automatically by ml/calibration.py
    (run after IBJA append each CI cycle); valid flips to True once 30 overlap pairs
    accumulate, after which horizon arrays are expressed in Tanishq retail units.

    notification_state: optional NotificationState used to compute calibration_just_unlocked.
        True when calibration is newly valid and T6 has never fired (last_t6_fired_date_ist=="").
    """
    from ml.notifications import compute_chronos_lean, compute_dir_acc_30f

    if probe.get("status") != "success":
        return {
            "status": probe.get("status", "failed"),
            "lean_direction": "neutral",
            "lean_strength_pct": 0.0,
            "direction_acc_30f": None,
            "direction_prob_basis": "base_rate_fallback",
            "horizon_p10": None,
            "horizon_p50": None,
            "horizon_p90": None,
            "model_version": probe.get("model_version"),
            "calibration_applied": False,
            "calibration_just_unlocked": False,
            "majority_direction": "neutral",
            "direction_consensus": 0.0,
        }

    lean_direction_raw, lean_strength_pct = compute_chronos_lean(probe)
    lean_direction = "neutral" if lean_direction_raw == "flat" else lean_direction_raw

    dir_acc = compute_dir_acc_30f(backtest) if backtest else None

    ibja_forecast: list[dict] = probe.get("ibja_forecast", [])
    horizon_p10: list[float] | None = [d["p10"] for d in ibja_forecast] if ibja_forecast else None
    horizon_p50: list[float] | None = [d["p50"] for d in ibja_forecast] if ibja_forecast else None
    horizon_p90: list[float] | None = [d["p90"] for d in ibja_forecast] if ibja_forecast else None

    cal_applied = False
    if calibration.get("valid") and horizon_p50 is not None:
        slope = calibration.get("slope")
        intercept = calibration.get("intercept")
        if slope is not None and intercept is not None:
            cal = lambda v: round(slope * v + intercept, 2)  # noqa: E731
            horizon_p10 = [cal(v) for v in horizon_p10] if horizon_p10 else None
            horizon_p50 = [cal(v) for v in horizon_p50]
            horizon_p90 = [cal(v) for v in horizon_p90] if horizon_p90 else None
            cal_applied = True

    calibration_just_unlocked = (
        bool(calibration.get("valid"))
        and notification_state is not None
        and notification_state.last_t6_fired_date_ist == ""
    )

    return {
        "status": "success",
        "lean_direction": lean_direction,
        "lean_strength_pct": lean_strength_pct,
        "direction_acc_30f": round(dir_acc, 3) if dir_acc is not None else None,
        "direction_prob_basis": "base_rate_fallback",
        "horizon_p10": horizon_p10,
        "horizon_p50": horizon_p50,
        "horizon_p90": horizon_p90,
        "model_version": probe.get("model_version"),
        "calibration_applied": cal_applied,
        "calibration_just_unlocked": calibration_just_unlocked,
        "majority_direction": probe.get("majority_direction", "neutral"),
        "direction_consensus": float(probe.get("direction_consensus") or 0.0),
    }


def _try_ibja_calibrated(
    calibration: dict,
    data_dir: Path,
    now: datetime,
) -> (
    tuple[
        int,
        str,
        int | None,
        int | None,
        str,
        str | None,
        int | None,
        str,
        str | None,
        float | None,
        str | None,
    ]
    | None
):
    """Tier 2: IBJA-calibrated estimate. Returns None on any gate failure.

    Gates (all must pass):
      - calibration.valid == True AND slope/intercept/residual_std present
      - IBJA pm_916 row exists AND its age <= _IBJA_DISPLAY_MAX_AGE_DAYS
    Does NOT touch scraped_at (ADR 021). Caller is responsible for the
    Tanishq-freshness gate (tier 1) before reaching here.

    Returns (current_22k, price_source, est_low, est_high, ibja_asof,
    band_method, nominal_coverage, freshness_stratum, residual_quantile_source,
    band_half_width, band_unavailable_reason). est_low/est_high/band_half_width
    are None (and band_unavailable_reason is set) when no empirically-validated
    band can be produced -- see the band-sizing block below.
    """
    if not calibration.get("valid"):
        return None

    slope = calibration.get("slope")
    intercept = calibration.get("intercept")
    residual_std = calibration.get("residual_std")
    if slope is None or intercept is None or residual_std is None:
        return None

    # Band sizing: EMPIRICAL |residual| quantile at the explicit NOMINAL_COVERAGE_PCT
    # level (see ml.calibration), not a Gaussian one-sigma assumption. A walk-forward
    # coverage audit (fit on pairs strictly before each scored date, matching this
    # module's actual static-refit behavior; score against EMPIRICAL quantiles of
    # that same fit's in-sample residuals; no future leakage) found the previous
    # approach -- residual_std_oos applied as if it were a symmetric-normal band --
    # gave 45.3% observed coverage against a 68.3%-implied nominal at n=75. The
    # empirical-quantile band above -- using the SAME recency weights as the fit
    # (_weighted_percentile, not a plain quantile; an unweighted quantile was
    # tried first and still over-covered, traced to stale early-window residuals
    # inflating it) -- measured 83.1% observed vs 80% nominal at n=65 (45
    # same-day + 20 asof-matched carry-forward scored days; Wilson 95% CI
    # [72.2%, 90.3%], n=65 -- see the PR that introduced this comment for the
    # full table; this dataset cannot resolve differences smaller than roughly
    # 18-22 percentage points at this sample size).
    # calibration.json files predating this fix (schema_version < 3) have no
    # residual_abs_quantiles key. The OLD fallback here substituted the Gaussian
    # residual_std_oos/residual_std band as if it were a symmetric-normal
    # interval -- a walk-forward audit of exactly that substitution found 45.3%
    # empirical coverage against its own 68.3% nominal claim (session dated
    # 2026-08-27): a band that LOOKS validated but silently isn't. Priority
    # order now, per that finding:
    #   1. calibration.json has residual_abs_quantiles -- use it (normal path).
    #   2. it doesn't, but the raw source data to fit one on the fly exists --
    #      run the real fit (ml.calibration.fit_calibration, read-only, never
    #      writes calibration.json -- that stays ml.calibration's own job on
    #      its own refit cadence) and use ITS residual_abs_quantiles.
    #   3. neither -- suppress the band entirely (no est_low/est_high) rather
    #      than emit one this session has measured as unreliable.
    # Never (2) and (3) both fail into a Gaussian substitute again, and never
    # emit est_low/est_high together with nominal_coverage=None.
    residual_abs_quantiles = calibration.get("residual_abs_quantiles")
    nominal_key = str(NOMINAL_COVERAGE_PCT)
    fit_date = calibration.get("fit_date")
    fit_n = calibration.get("n_observations")
    band_half_width: float | None = None
    band_method: str | None = None
    nominal_coverage: int | None = None
    residual_quantile_source: str | None = None
    band_unavailable_reason: str | None = None

    if residual_abs_quantiles and nominal_key in residual_abs_quantiles:
        band_half_width = residual_abs_quantiles[nominal_key]
        band_method = "empirical_quantile"
        nominal_coverage = NOMINAL_COVERAGE_PCT
        # Full provenance for this specific number: which fit's in-sample residual
        # pool it was drawn from, so a forecast.json snapshot is self-auditable
        # without cross-referencing calibration.json's own history.
        residual_quantile_source = (
            f"calibration.residual_abs_quantiles[{nominal_key}] "
            f"(in_sample, fit_date={fit_date}, n={fit_n})"
        )
    else:
        try:
            import pandas as pd

            from ml.calibration import fit_calibration

            fallback_ibja_df = sanitize_ibja(pd.read_parquet(data_dir / "ibja_rates.parquet"))
            fallback_prices_raw = json.loads((data_dir / "prices.json").read_text())
            fallback_rows = [
                {"date": r["timestamp"][:10], "22k": float(r["22k"])}
                for r in fallback_prices_raw
                if r.get("timestamp")
                and r.get("22k") is not None
                # ADR 059: IBJA-derived rows (retailer takedown) are not observations;
                # fitting IBJA against them yields a meaningless zero-width band.
                and not str(r.get("source", "")).startswith("ibja_calibrated")
            ]
            fallback_tanishq_df = (
                pd.DataFrame(fallback_rows).sort_values("date").groupby("date").last().reset_index()
            )
            # run_oos_validation=False: this is a live-serving read path, not a
            # refit -- only the in-sample residual_abs_quantiles are needed here,
            # so skip walk_forward_validate's extra work.
            fresh_params = fit_calibration(
                fallback_ibja_df, fallback_tanishq_df, run_oos_validation=False
            )
            fresh_quantiles = fresh_params.residual_abs_quantiles or {}
            if nominal_key in fresh_quantiles:
                band_half_width = fresh_quantiles[nominal_key]
                band_method = "empirical_quantile_on_the_fly"
                nominal_coverage = NOMINAL_COVERAGE_PCT
                residual_quantile_source = (
                    "on_the_fly fit_calibration (calibration.json missing "
                    f"residual_abs_quantiles; fit_date={fresh_params.fit_date}, "
                    f"n={fresh_params.n_observations})"
                )
        except Exception as exc:
            logger.warning("_try_ibja_calibrated: on-the-fly quantile fit failed: %s", exc)

        if band_half_width is None:
            band_unavailable_reason = (
                "calibration.json lacks residual_abs_quantiles and an on-the-fly fit "
                "could not be produced (insufficient overlap data or fit failure) -- "
                "suppressing the band rather than substituting the Gaussian "
                "residual_std_oos band this session measured at 45.3% coverage "
                "against its own 68.3% nominal claim"
            )
            logger.warning("_try_ibja_calibrated: %s", band_unavailable_reason)

    # Resilient IBJA parquet read
    try:
        import pandas as pd  # local import — pandas not needed on the cold path

        parquet_path = data_dir / "ibja_rates.parquet"
        ibja_df = sanitize_ibja(pd.read_parquet(parquet_path))  # a 0 rate is no rate
        valid_rows = ibja_df[ibja_df["pm_916"].notna()].sort_values("date")
        if valid_rows.empty:
            logger.warning("_try_ibja_calibrated: no non-null pm_916 rows — skipping")
            return None
        latest_ibja = valid_rows.iloc[-1]
        ibja_date_str: str = str(latest_ibja["date"])[:10]  # "YYYY-MM-DD"
        pm_916 = float(latest_ibja["pm_916"])
        ibja_fix = "pm"
        # A newer day's AM fix beats the previous day's PM (see _IBJA_AM_PUBLISH_UTC): on a
        # morning when the market moves, the PM-only estimate showed yesterday's level all day.
        has_am = "am_916" in ibja_df.columns
        am_rows = (ibja_df[ibja_df["am_916"].notna()] if has_am else ibja_df.iloc[0:0]).copy()
        am_rows["_d"] = am_rows["date"].astype(str).str[:10]
        newer_am = am_rows[am_rows["_d"] > ibja_date_str].sort_values("_d")
        if not newer_am.empty:
            ibja_date_str = str(newer_am.iloc[-1]["_d"])
            pm_916 = float(newer_am.iloc[-1]["am_916"])
            ibja_fix = "am"
    except FileNotFoundError:
        logger.info("_try_ibja_calibrated: ibja_rates.parquet not found — skipping")
        return None
    except Exception as exc:
        logger.warning("_try_ibja_calibrated: parquet read failed: %s — skipping", exc)
        return None

    # IBJA publication datetime: ~17:00 IST = 11:30 UTC on the row's date
    try:
        y, m, d = int(ibja_date_str[:4]), int(ibja_date_str[5:7]), int(ibja_date_str[8:10])
        publish = _IBJA_AM_PUBLISH_UTC if ibja_fix == "am" else _IBJA_PUBLISH_UTC
        ibja_asof_dt = datetime(y, m, d, publish[0], publish[1], tzinfo=UTC)
    except Exception as exc:
        logger.warning("_try_ibja_calibrated: could not parse ibja date %r: %s", ibja_date_str, exc)
        return None

    ibja_age_days = (now - ibja_asof_dt).total_seconds() / 86400
    if ibja_age_days >= _IBJA_DISPLAY_MAX_AGE_DAYS:
        logger.info(
            "_try_ibja_calibrated: IBJA %s is %.1fd old (>= %dd) — genuinely stale",
            ibja_date_str,
            ibja_age_days,
            _IBJA_DISPLAY_MAX_AGE_DAYS,
        )
        return None

    # All gates passed — compute calibrated estimate. est_low/est_high stay
    # None when band_half_width couldn't be produced (see band-sizing block
    # above) -- never emit a bounded range next to nominal_coverage=None.
    ibja_per_g = pm_916 / 10.0
    ibja_calibrated_22k = round(slope * ibja_per_g + intercept)
    if ibja_calibrated_22k <= 0:  # never let a degenerate fit/rate become the displayed price
        logger.warning(
            "_try_ibja_calibrated: non-positive estimate Rs.%d - skipping", ibja_calibrated_22k
        )
        return None
    est_low = round(ibja_calibrated_22k - band_half_width) if band_half_width is not None else None
    est_high = round(ibja_calibrated_22k + band_half_width) if band_half_width is not None else None
    ibja_asof_iso = ibja_asof_dt.isoformat()

    # freshness_stratum: same_day vs carry_forward. Emitted for auditability
    # and future conditioning, but NOT yet used to change band_half_width above
    # -- the same walk-forward audit stratified by this exact split and found
    # it underpowered to resolve at current n (same-day n=45, carry-forward
    # n=20; Wilson 95% CIs overlap almost entirely at every nominal level
    # tested, and the sign of the tiny observed gap flips across levels, which
    # is itself evidence of noise rather than a real freshness effect). Do not
    # start conditioning band_half_width on this field until a re-measurement
    # with materially more carry-forward history shows a resolvable, consistent
    # difference -- see the PR that introduced this field for the full table.
    gap_days = (now.date() - ibja_asof_dt.date()).days
    freshness_stratum = "same_day" if gap_days == 0 else "carry_forward"

    band_str = f"[Rs.{est_low}-Rs.{est_high}]" if band_half_width is not None else "[no band]"
    logger.info(
        "_try_ibja_calibrated: ibja_per_g=%.2f -> Rs.%d %s  ibja_date=%s (%s fix)  "
        "band_method=%s  freshness=%s (gap=%dd)",
        ibja_per_g,
        ibja_calibrated_22k,
        band_str,
        ibja_date_str,
        ibja_fix,
        band_method,
        freshness_stratum,
        gap_days,
    )
    return (
        ibja_calibrated_22k,
        "ibja_calibrated",
        est_low,
        est_high,
        ibja_asof_iso,
        band_method,
        nominal_coverage,
        freshness_stratum,
        residual_quantile_source,
        band_half_width,
        band_unavailable_reason,
    )


def _try_fusion_fallback(
    data_dir: Path,
    now: datetime | None = None,
) -> tuple[int, str, int, int, str | None, list[str], None, None, None, None, float, None] | None:
    """Tier 3: live GRT + Malabar national consensus, only reached when both
    Tanishq and IBJA-calibrated are unavailable this cycle. Reuses ml.fusion's
    tested national-benchmark engine (ADR 026) — not new modelling. Kalyan was
    retired from this tier 2026-10-05 (ADR 070).
    Returns None if every fusion source also fails this cycle (true last resort).
    band_half_width is always populated here (degraded_band_half_width computes it
    deterministically) -- band_unavailable_reason is always None on this tier.
    """
    from ml.fusion import degraded_band_half_width, fuse_national_benchmark
    from ml.retailers import is_enabled
    from ml.sources.base import SourceNetworkError, SourceStructureError
    from ml.sources.grt import fetch_grt
    from ml.sources.malabar import fetch_malabar

    now_utc = now or datetime.now(UTC)

    def _fresh(reading) -> bool:
        age_h = (now_utc - reading.observed_at).total_seconds() / 3600
        if age_h > _FUSION_MAX_AGE_H:
            logger.warning(
                "_try_fusion_fallback: %s reading is %.1fh old (> %.0fh) — not shown",
                reading.source,
                age_h,
                _FUSION_MAX_AGE_H,
            )
            return False
        return True

    national_readings = []
    for name, fetch_fn in (("grt", fetch_grt), ("malabar", fetch_malabar)):
        if not is_enabled(name):  # ADR 059 takedown switch: never fetched, never shown
            logger.info("_try_fusion_fallback: %s disabled in config/retailers.json", name)
            continue
        try:
            reading = fetch_fn()
        except (SourceNetworkError, SourceStructureError) as exc:
            logger.warning("_try_fusion_fallback: %s failed: %s", name, exc)
            continue
        if _fresh(reading):
            national_readings.append(reading)

    if not national_readings:
        logger.warning("_try_fusion_fallback: all national sources failed — no fallback available")
        return None

    national = fuse_national_benchmark(national_readings)

    band_half_width = degraded_band_half_width(national)
    current = round(national.value)
    est_low = round(national.value - band_half_width)
    est_high = round(national.value + band_half_width)
    sources_used = list(national.sources_used)

    logger.info(
        "_try_fusion_fallback: consensus Rs.%d [Rs.%d-Rs.%d] from %s",
        current,
        est_low,
        est_high,
        sources_used,
    )
    return (
        current,
        "fusion_consensus",
        est_low,
        est_high,
        None,
        sources_used,
        None,
        None,
        None,
        None,
        band_half_width,
        None,
    )


def _select_price_source(
    current_22k: int,
    scraped_at: str,
    calibration: dict,
    data_dir: Path,
    now: datetime,
) -> tuple[
    int,
    str,
    int | None,
    int | None,
    str | None,
    list[str] | None,
    str | None,
    int | None,
    str | None,
    str | None,
    float | None,
    str | None,
]:
    """Select the displayed current price per ADR 025's source hierarchy (+ tier 3).

    IBJA-calibrated is the PRIMARY source; a fresh Tanishq scrape is an
    ENRICHMENT that overrides it with a confirmed retail reading when available.
    Tanishq being stale is the expected steady state (sustained Cloudflare block,
    not an error) — it silently yields to the IBJA-calibrated estimate rather
    than being treated as a failure.

    Returns (current_22k, price_source, est_low, est_high, ibja_asof, fusion_sources,
    band_method, nominal_coverage, freshness_stratum, residual_quantile_source,
    band_half_width, band_unavailable_reason). The last six are only populated on
    tier 2 (ibja_calibrated) / tier 3 (fusion_consensus, band_half_width +
    band_unavailable_reason only) as applicable -- None on every other tier.
    Falls back to (current_22k, "tanishq_scrape", None, None, None, None, None,
    None, None, None, None, None) — using the last-confirmed Tanishq reading —
    when every tier fails.

    Tier 1 gate: Tanishq scrape age <= _STALE_THRESHOLD_H — wins outright.
    Tier 2 gates (see _try_ibja_calibrated): calibration.valid, slope/intercept/
      residual_std present, IBJA pm_916 row exists and age <= _IBJA_DISPLAY_MAX_AGE_DAYS.
    Tier 3 (see _try_fusion_fallback): fires only when both Tanishq and IBJA are
      unavailable this cycle — a live GRT/Malabar consensus fetch. An
      individual fusion source failing is normal (same as any single source going
      quiet); only "all national fusion sources failed too" makes tier 3 itself
      return None and fall through to the final last-known-Tanishq-price noop.
    Does NOT touch scraped_at (ADR 021).
    Does NOT modify the Chronos-horizon calibration block in _build_chronos_companion.
    """
    _noop: tuple[
        int,
        str,
        int | None,
        int | None,
        str | None,
        list[str] | None,
        str | None,
        int | None,
        str | None,
        str | None,
        float | None,
        str | None,
    ] = (
        current_22k,
        "tanishq_scrape",
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
    )

    from ml.retailers import is_enabled

    # ADR 059 takedown switch: with Tanishq off, tiers 1 and 4 (both of which display
    # a Tanishq reading) are skipped entirely; only IBJA-calibrated / fusion remain.
    tanishq_on = is_enabled("tanishq")
    ibja_result = None
    if tanishq_on:
        try:
            scraped_dt = datetime.fromisoformat(scraped_at.replace("Z", "+00:00"))
            scrape_age_h = (now - scraped_dt).total_seconds() / 3600
        except Exception:
            logger.warning("_select_price_source: could not parse scraped_at %r", scraped_at)
            return _noop

        if scrape_age_h <= _STALE_THRESHOLD_H:
            # tier 1: Tanishq fresh — wins, unless it disagrees grossly with the
            # same cycle's IBJA-calibrated estimate (ADR 059 plausibility gate).
            ibja_result = _try_ibja_calibrated(calibration, data_dir, now)
            if ibja_result is None:
                return _noop
            deviation = abs(current_22k - ibja_result[0]) / ibja_result[0]
            if deviation <= _TANISHQ_IBJA_MAX_DEVIATION:
                return _noop
            logger.warning(
                "_select_price_source: fresh Tanishq Rs.%d is %.1f%% from IBJA-calibrated "
                "Rs.%d (> %.0f%%) — treated as suspect, not displayed this cycle",
                current_22k,
                deviation * 100,
                ibja_result[0],
                _TANISHQ_IBJA_MAX_DEVIATION * 100,
            )

    if ibja_result is None:
        ibja_result = _try_ibja_calibrated(calibration, data_dir, now)
    if ibja_result is not None:
        (
            current,
            source,
            est_low,
            est_high,
            ibja_asof,
            band_method,
            nominal_coverage,
            freshness,
            quantile_source,
            band_half_width,
            band_unavailable_reason,
        ) = ibja_result
        # tier 2 — fusion_sources=None (not a fusion tier)
        return (
            current,
            source,
            est_low,
            est_high,
            ibja_asof,
            None,
            band_method,
            nominal_coverage,
            freshness,
            quantile_source,
            band_half_width,
            band_unavailable_reason,
        )

    fusion_result = _try_fusion_fallback(data_dir, now)
    if fusion_result is not None:
        return fusion_result  # tier 3

    if not tanishq_on:
        raise RetailerDisabledNoSourceError(
            "Tanishq is disabled (config/retailers.json) and neither IBJA-calibrated nor "
            "the fusion tier produced a price this cycle — refusing to fall back to a "
            "Tanishq reading; forecast.json left unchanged"
        )
    return _noop  # tier 4: last-known Tanishq price, everything else failed


def main(now: datetime | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if now is None:
        now = datetime.now(UTC)

    # 1. Current price
    prices: list[dict] = _load_json(DATA_DIR / "prices.json") or []
    if not prices:
        raise RuntimeError("prices.json not found or empty")
    latest = sorted(prices, key=lambda x: x["timestamp"])[-1]
    current_22k = int(latest["22k"])
    scraped_at: str = latest["timestamp"]
    real_readings_count = len(prices)
    logger.info(
        "Current 22K: Rs.%d  scraped=%s  readings=%d",
        current_22k,
        scraped_at,
        real_readings_count,
    )

    # 2. Conformal PI from backtest naive errors — h=1 (next trading day), matching
    # the horizon ml.metrics.compute_band_coverage actually tests (ADR 022).
    backtest: dict = _load_json(DATA_DIR / "backtest.json") or {}
    pi_result = _compute_conformal_pi(backtest, horizon_idx=0)
    if pi_result is None:
        fold_count = len(backtest.get("folds", []))
        logger.warning(
            "Insufficient backtest fold data (%d valid folds, need %d); "
            "writing model_status=insufficient_backtest_history",
            fold_count,
            _MIN_CONFORMAL_FOLDS,
        )
        predicted_at = now
        target_time = (predicted_at + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        result: dict = {
            "predicted_at": predicted_at.isoformat(),
            "target_window": "5d",
            "real_readings_count": real_readings_count,
            "current_22k": current_22k,
            "scraped_at": scraped_at,
            "price_source": "tanishq_scrape",
            "est_low": None,
            "est_high": None,
            "ibja_asof": None,
            "fusion_sources": None,
            "band_method": None,
            "nominal_coverage": None,
            "freshness_stratum": None,
            "residual_quantile_source": None,
            "band_half_width": None,
            "band_unavailable_reason": None,
            "model_status": "insufficient_backtest_history",
            "model_version": "naive_flat_hold",
            "model_fallback": False,
            "warmup": False,
            "predicted_22k": current_22k,
            "lower": None,
            "upper": None,
            "target_time": target_time.isoformat(),
        }
        _assert_positive_forecast(current_22k=current_22k, predicted_22k=current_22k)
        DATA_DIR.mkdir(exist_ok=True)
        (DATA_DIR / "forecast.json").write_text(json.dumps(result, indent=2) + "\n")
        return
    conformal_pi_half, naive_mae_recent_30 = pi_result

    # Separate h=5 reference purely to floor ml.volatility's dynamic 5-day estimate —
    # that estimate is a genuinely different (realized-vol-scaled) 5-day quantity and
    # must not silently inherit the h=1 band's magnitude. Same fold-count gate as the
    # h=1 call above, so this cannot be None when pi_result above succeeded.
    pi_result_5d = _compute_conformal_pi(backtest, horizon_idx=4)
    conformal_pi_half_5d = pi_result_5d[0] if pi_result_5d is not None else conformal_pi_half

    logger.info(
        "Conformal PI half=Rs.%.1f (h1)  naive_mae_recent_30=%.1f  vol-floor ref=Rs.%.1f (h5)",
        conformal_pi_half,
        naive_mae_recent_30,
        conformal_pi_half_5d,
    )

    calibration: dict = _load_json(DATA_DIR / "calibration.json") or {}
    (
        current_22k,
        price_source,
        est_low,
        est_high,
        ibja_asof,
        fusion_sources,
        band_method,
        nominal_coverage,
        freshness_stratum,
        residual_quantile_source,
        band_half_width,
        band_unavailable_reason,
    ) = _select_price_source(current_22k, scraped_at, calibration, DATA_DIR, now)

    # 3. Headline: naive flat-hold
    predicted_22k = current_22k
    lower = round(current_22k - conformal_pi_half)
    upper = round(current_22k + conformal_pi_half)

    # 3a. Dynamic vol context — magnitude-of-movement estimate, NOT a forecast (ADR 005).
    # Floored against the h=5 reference (conformal_pi_half_5d), not the h=1 displayed
    # band — this is a genuinely-5-day-scaled realized-vol estimate (ml/volatility.py).
    vol_ctx = compute_vol_context(prices, conformal_pi_half_5d)
    logger.info(
        "Vol context: method=%s  half_width=Rs.%d  regime=%s  is_degraded=%s",
        vol_ctx["method"],
        vol_ctx["half_width"],
        vol_ctx["regime"],
        vol_ctx["is_degraded"],
    )

    headline: dict = {
        "method": "naive_flat_hold",
        "predicted_22k": predicted_22k,
        "lower": lower,
        "upper": upper,
        "conformal_pi_half": conformal_pi_half,
        "naive_mae_recent_30": naive_mae_recent_30,
        "vol_context": dict(vol_ctx),
    }

    # 3b. Next-fix model (ADR 064): when the global close after the latest IBJA fix is known and no
    # newer AM fix is out, the headline becomes the model's forecast and range instead of flat-hold.
    # The fix the displayed price reflects: the estimate tiers carry it in ibja_asof; a Tanishq
    # reading reflects the latest fix published before it was read.
    price_read_at = ibja_asof if price_source != "tanishq_scrape" and ibja_asof else scraped_at
    previous_forecast = _load_json(DATA_DIR / "forecast.json")  # read before step 7 overwrites it
    next_fix = _next_fix_block(now, current_22k, calibration, price_read_at)
    if next_fix.get("active") is not True:
        next_fix["down_since"] = _down_since(previous_forecast, now)
    if next_fix.get("active"):
        predicted_22k = next_fix["predicted_22k"]
        lower = next_fix["lower"]
        upper = next_fix["upper"]
        headline.update(
            method=next_fix["model_version"],
            predicted_22k=predicted_22k,
            lower=lower,
            upper=upper,
        )

    # 4. Chronos companion (read from probe; never call Chronos directly)
    probe: dict = _load_json(DATA_DIR / "chronos_probe.json") or {}
    from ml.notifications import STATE_PATH, load_state

    notification_state = load_state(STATE_PATH)
    chronos_companion = _build_chronos_companion(probe, backtest, calibration, notification_state)
    model_fallback = probe.get("status") != "success"

    # 5. Driver-context attribution (log decomposition — DESCRIPTIVE, not a forecast).
    # Wrapped in try/except so a drivers.py failure never blocks inference (norm #8).
    try:
        driver_context = compute_driver_attribution(data_dir=DATA_DIR)
    except Exception as exc:
        logger.warning("drivers: compute_driver_attribution failed: %s", exc)
        driver_context = None

    # 6. Timestamps
    predicted_at = now
    target_time = (predicted_at + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    # 7. Write forecast.json — new nested schema + top-level aliases for PWA compat
    result: dict = {
        "predicted_at": predicted_at.isoformat(),
        "target_window": "5d",
        "headline": headline,
        "chronos_companion": chronos_companion,
        "driver_context": driver_context,
        "real_readings_count": real_readings_count,
        "current_22k": current_22k,
        "scraped_at": scraped_at,
        "price_source": price_source,
        "est_low": est_low,
        "est_high": est_high,
        "ibja_asof": ibja_asof,
        "fusion_sources": fusion_sources,
        # Band provenance for est_low/est_high (tier 2 / ibja_calibrated only;
        # None on every other tier). band_method is "empirical_quantile" when
        # sized from ml.calibration's residual_abs_quantiles at nominal_coverage
        # %, or a fallback name when calibration.json predates that field.
        # residual_quantile_source names exactly which fit's residual pool that
        # number came from. freshness_stratum records same_day vs carry_forward
        # IBJA staleness -- measured and NOT conditioned on: same_day mean
        # |residual| 70.0 Rs/g vs carry_forward 71.1 Rs/g (n=45/n=20), a
        # negligible, sign-flipping-across-nominal-levels difference that does
        # not support a freshness-conditioned band width at this sample size
        # (session dated 2026-08-27). Field kept for future re-measurement once
        # more carry-forward history accumulates.
        "band_method": band_method,
        "nominal_coverage": nominal_coverage,
        "freshness_stratum": freshness_stratum,
        "residual_quantile_source": residual_quantile_source,
        # Explicit half-width behind est_low/est_high, so a consumer (app.js's
        # copy) derives its own accuracy claim from this number instead of
        # independently recomputing one from calibration.json fields that may
        # not match which band_method actually produced est_low/est_high.
        # band_unavailable_reason is set (est_low/est_high/band_half_width all
        # None) when no empirically-validated band could be produced -- never a
        # band with nominal_coverage=None (see _try_ibja_calibrated).
        "band_half_width": band_half_width,
        "band_unavailable_reason": band_unavailable_reason,
        "model_fallback": model_fallback,
        # Top-level aliases — read by app.js, drift.py, metrics.py, notifications.py.
        # Removed in a follow-up PWA-update PR after the new schema is rendered in the UI.
        "predicted_22k": predicted_22k,
        "lower": lower,
        "upper": upper,
        "target_time": target_time.isoformat(),
        "model_status": "nextfix_headline" if next_fix.get("active") else "naive_headline",
        "model_version": next_fix["model_version"] if next_fix.get("active") else "naive_flat_hold",
        "warmup": False,
        "next_fix": next_fix,
    }

    _assert_positive_forecast(
        current_22k=current_22k, predicted_22k=predicted_22k, lower=lower, upper=upper
    )
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "forecast.json").write_text(json.dumps(result, indent=2) + "\n")
    logger.info(
        "Forecast written: Rs.%d [%d-%d]  lean=%s  dir_acc=%s",
        predicted_22k,
        lower,
        upper,
        chronos_companion.get("lean_direction"),
        chronos_companion.get("direction_acc_30f"),
    )


# Direction wording: below this distance from 50% the next move is "too close to call".
_DIRECTION_MIN_EDGE = 0.05


def _live_monitor_summary(lm: object) -> dict:
    """The small public summary of ADR 075's live-only monitor (counts and flags, no prices).

    ``checked`` False when the monitor did not run (an old state or a failed run): the T18
    coverage alert then stays silent and the page is unaffected."""
    if not isinstance(lm, dict) or not isinstance(lm.get("error"), dict):
        return {"checked": False}
    err, cov = lm["error"], lm.get("coverage") or {}
    return {
        "checked": True,
        "rule_sha256": lm.get("rule_sha256"),
        "n_live": err.get("n_live"),
        "error_breach": bool(err.get("breach")),
        "coverage_n_live": cov.get("n_live"),
        "coverage_live": cov.get("coverage"),
        "coverage_e_value": cov.get("e_value"),
        "coverage_alert": bool(lm.get("coverage_alert")),
    }


def _down_since(previous: object, now: datetime) -> str:
    """When the next-fix model went down (ISO UTC): the previous forecast's ``down_since`` while it
    was down too, else its own ``predicted_at`` if it was down without that key (written before the
    key existed), else ``now``. Fails soft: an unreadable previous forecast means ``now``.

    scripts/live_freshness.py pages when the model has been down longer than a limit, and the daily
    summary says since when; both need the start of the streak, not of the latest run.
    """
    try:
        nf = previous.get("next_fix") if isinstance(previous, dict) else None
        if isinstance(nf, dict) and nf.get("active") is not True:
            for stamp in (nf.get("down_since"), previous.get("predicted_at")):  # type: ignore[union-attr]
                if isinstance(stamp, str) and stamp:
                    datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                    return stamp
    except (ValueError, TypeError, AttributeError):
        pass
    return now.isoformat()


def _next_fix_block(
    now: datetime, current_22k: int, calibration: dict, scraped_at: str | None = None
) -> dict:
    """forecast.json's ``next_fix`` block: the next IBJA fix forecast (ADR 064/065), mapped to the
    shop price. Active all day; ``mode`` says which window (after the US close: the model; after an
    AM fix or a PM fix: hold that fix).

    Never raises: any failure returns {"active": False, "reason": "error: ..."} and the headline
    stays flat-hold (norm #8, inference must always write forecast.json).
    """
    try:
        from ml import nextfix
        from ml.direction.gate import is_signal_promoted

        macro = None
        try:
            from ml.macro import load_macro_features

            macro = load_macro_features()
        except Exception as exc:  # the label seed alone still gives the track record
            logger.warning("next_fix: macro cache unavailable (%s)", exc)
        out = nextfix.run(now=now, macro=macro, data_dir=DATA_DIR)
        fc, ev, windows = out["forecast"], out["eval"], out.get("windows") or {}
        block: dict = {"active": bool(fc.get("active")), "reason": fc.get("reason")}
        if ev.get("ready"):
            d = ev["direction"]
            block["track_record"] = {
                "n": ev["n"],
                "n_forward": ev.get("n_forward", 0),
                "first_d0": ev["first_d0"],
                "last_d0": ev["last_d0"],
                "mae_model": ev["mae_model"],
                "mae_flat": ev["mae_flat"],
                "mae_change_pct": ev["mae_change_pct"],
                "mae_change_ci95": ev["mae_change_ci95"],
                "dm_p": round(ev["dm_p"], 4),
                "wilcoxon_p": round(ev["wilcoxon_p"], 4),
                "direction_accuracy": round(d["accuracy"], 4),
                "direction_accuracy_ci95": ev["direction_accuracy_ci95"],
                "always_up_accuracy": round(d["always_up_accuracy"], 4),
                "direction_p_value": round(d["p_value"], 4),
                "direction_ece": round(d["ece"], 4),
                "direction_gate_ship": bool(ev["direction_gate"]["ship"]),
                "direction_gate_reason": ev["direction_gate"]["reason"],
                "timing_gate_ship": bool(ev["timing_gate"]["ship"]),
                "range_coverage": ev["range_coverage"],
                "range_coverage_ci95": ev["range_coverage_ci95"],
                "range_n": ev["range_n"],
                "range_mean_width_ibja": ev["range_mean_width"],
            }
        dm = out.get("demotion") or {}
        block["demotion"] = {  # ADR 068: sticky; the notification trigger T16 reads this
            "demoted": bool(dm.get("demoted")),
            "since": dm.get("since"),
            "reasons": dm.get("reasons", []),
            "rules_breaching_now": dm.get("rules_breaching_now", []),
            "checked": bool(dm.get("checked")),
            "live_monitor": _live_monitor_summary(dm.get("live_monitor")),  # ADR 075; T18 reads it
        }
        lgi = fc.get("leak_guard")  # ADR 073: the runtime leak guard (names and times, no rates)
        block["leak_guard"] = (
            lgi if isinstance(lgi, dict) else {"checked": False, "n_inputs": 0, "violations": []}
        )
        ch = out.get("champion")
        if ch:  # ADR 072: which model is live; the notification trigger T17 reads this
            block["champion"] = {
                k: ch.get(k)
                for k in (
                    "id",
                    "since",
                    "promoted_now",
                    "unreadable",
                    "pinned",
                    "fallback",
                    "effective_id",
                    "history_len",
                    "last_change",
                )
            }
        block["windows"] = {
            k: {kk: v for kk, v in rec.items() if kk not in ("conformal_q", "vol_now")}
            for k, rec in windows.items()
        }
        if not block["active"]:
            return block
        slope = float(calibration.get("slope") or 1.0) if calibration.get("valid", True) else 1.0
        ref = None
        if scraped_at and out.get("ibja") is not None:
            read_at = datetime.fromisoformat(scraped_at.replace("Z", "+00:00"))
            ref = nextfix.ref_fix(out["ibja"], read_at)
        retail = nextfix.to_retail(fc, float(current_22k), slope, ref)
        mode = fc["mode"]
        if mode == "after_us_close":
            tr = block.get("track_record", {})
            range_record = {"coverage": tr.get("range_coverage"), "n": tr.get("range_n")}
        else:
            rec = windows.get("am_to_pm" if mode == "after_morning_rate" else "pm_to_am", {})
            range_record = {"coverage": rec.get("range_coverage"), "n": rec.get("n")}
            if (fc.get("hourly") or {}).get("live") is True:
                # ADR 083: the band's retrospective coverage was measured around the held fix, not
                # around the hourly figure now shown, so it is not quoted for this range.
                range_record = {"coverage": None, "n": None}
        block.update(
            mode=mode,
            model_version=fc["model_version"],
            base_kind=fc["base_kind"],
            base_date=fc["base_date"],
            base_ibja=fc["base"],
            predicted_ibja=fc["pred"],
            target_kind=fc["target_kind"],
            range_record=range_record,
            **retail,
        )
        # ADR 083: only in the two hold windows; absent after the US close
        hl = out.get("hourly_live")
        if hl is not None:
            hl = {**hl, "live": bool((fc.get("hourly") or {}).get("live") is True)}
            if hl["live"]:
                hl["beta"] = fc["hourly"]["beta"]
                hl["g_now_bar_end"] = fc["hourly"]["g_now_bar_end"]
            elif (fc.get("hourly") or {}).get("reason"):
                hl["hold_reason"] = fc["hourly"]["reason"]
            block["hourly_live"] = hl
        sh, shev = fc.get("shadow"), out.get("shadow_eval") or {}
        if sh is not None:  # ADR 069: the ensemble, scored beside the live model, never shown
            block["shadow_ensemble"] = {
                "model_version": sh["model_version"],
                "predicted_ibja": sh["pred"],
                "p_up": sh["p_up"],
                "track_record": {
                    k: shev.get(k)
                    for k in ("n", "mae_model", "mae_flat", "mae_change_pct", "last_d0")
                },
            }
            if (ch or {}).get("id", "p3") != "p3":  # the shadow is P3 then, not the ensemble
                block["shadow_ensemble"]["shadow_model_version"] = sh["model_version"]
        if mode == "after_us_close":
            p_up = float(fc["p_up"])
            side = "up" if p_up >= 0.5 else "down"
            prob = p_up if side == "up" else 1.0 - p_up
            gate_ok = bool(block.get("track_record", {}).get("direction_gate_ship"))
            block["p_up"] = round(p_up, 4)
            block["direction"] = {
                "show": gate_ok and is_signal_promoted(),
                "side": side if prob - 0.5 >= _DIRECTION_MIN_EDGE else "unclear",
                "probability": round(prob, 4),
            }
        else:  # no evidence for a direction while holding the latest fix
            block["direction"] = {"show": False, "side": "unclear", "probability": None}
        logger.info(
            "next_fix: mode=%s Rs.%d [%d-%d] show_direction=%s",
            mode,
            retail["predicted_22k"],
            retail["lower"],
            retail["upper"],
            block["direction"]["show"],
        )
        return block
    except Exception as exc:
        logger.warning("next_fix: failed (%s); headline stays flat-hold", exc, exc_info=True)
        return {"active": False, "reason": f"error: {type(exc).__name__}"}


if __name__ == "__main__":
    main()
