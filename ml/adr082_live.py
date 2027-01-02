"""ml.adr082_live -- the live path for ADR 082's P4 point and its bands. OFF until a look passes.

Prepared before the looks so that a passing look needs only two constants and GG's decision:

  PROMOTED_P4    windows in which P4 passed its look (``after_us_close`` / ``after_morning_rate``)
  PROMOTED_BAND  the band that passed its look (``E3c`` or ``R4c``)

Both are empty here. ``apply`` then returns the forecast it was given (the same object), reads no
file and fetches nothing, so every published number is unchanged (tests/test_adr082_live.py).

What it does once switched on (ADR 082, Interpretation 2, point 6):

* **The number published is the number that was scored.** P4 at the latest ADR 082 issue slot of the
  next PM fix, from ``ml.shadow_082``'s own functions; nothing is recomputed between slots.
* **Range:** the promoted band around P4, else the current band's width around P4. A band that passed
  while P4 did not is NOT used here: it was scored around P4, so it feeds only the narrowing card.
* **Fallback:** no slot within 14 h of the fix (weekends), stale bars, a base fix that differs from
  the page's, a leak, a demotion or any error returns the current live model's forecast.
* **Demotion from day one:** ADR 068's rules and ADR 075's live check on P4's own live record. For
  the band, the live monitor of ``ml.band_monitor`` from its 10th live day (GG, 2026-12-26), and nothing
  else. Sticky, per window, in ``data/model_demotion_state__adr082_*.json``.
* **Alert only:** ADR 082's 30-day check (coverage outside [0.60, 0.95], or mean width above 1.25x the
  replaced band's) demotes nothing (GG, 2026-12-27, ``BAND_30D_RULE``). Its result goes into the same state
  files as ``alert_30d``, and the daily summary says it in one line (``scripts/gg_digest.band_alert_lines``).
* **The narrowing card** can show the band before P4 is decided (GG, 2026-12-26): the range only, never
  P4's value, and under the same monitor and alert on its own live days (``evaluate_card``).

``python -m ml.adr082_live`` (check-price.yml, right after the shadow writer) is what puts the band on the
card: ``publish_card``. It does nothing while ``PROMOTED_BAND`` is None.

P4's live decisions go in ``data/hourly_live_record.json``, the encrypted record of every forecast
published live, under their own window names, which ``ml.hourly_live`` ignores.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

PROMOTED_P4: frozenset[str] = frozenset()  # changed only after the P4 look, by GG's decision
PROMOTED_BAND: str | None = None  # changed only after the band look, by GG's decision
# The first target day (YYYY-MM-DD) that counts as one of the band's live days. Set together with
# PROMOTED_BAND, to the day it goes live: it does not delay the card, the `narrowing_range` flag does that.
PROMOTED_BAND_ON: str | None = None

P4_WINDOWS = ("after_us_close", "after_morning_rate")  # Interp. 6 tests only the first
BAND_FIELD = {"E3c": "half_e3c", "R4c": "half_r4c"}
BAND_DAYS = 30  # RULE["promotion"]["demotion"]: a rolling 30-day window
BAND_COVERAGE = (0.60, 0.95)
BAND_WIDTH_RATIO = 1.25
# GG's decision of 2026-12-27 (ADR 082, Interpretation 4), frozen by its hash (``band_30d_sha256``).
BAND_30D_RULE: dict[str, Any] = {
    "version": 1,
    "action": "alert",
    "alert_channel": "one line in the daily summary",
    "demotes": [],
    "only_demoter": "ml.band_monitor.BAND_LIVE_RULE",
    "window_live_days": BAND_DAYS,
    "coverage_outside": list(BAND_COVERAGE),
    "width_ratio_above": BAND_WIDTH_RATIO,
}


def band_30d_sha256(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(
        BAND_30D_RULE if rule is None else rule, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def version(window: str) -> str:
    return f"adr082_p4_{window}"


def record_window(window: str) -> str:
    return f"p4_{window}"


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(UTC)


# -- the forecast ------------------------------------------------------------------------------


def latest_pm_slot(now: datetime) -> tuple[pd.Timestamp, int, datetime] | None:
    """(target day, slot number, issue time) of the latest PM-target slot at or before ``now`` whose
    PM fix is still ahead, or None (after the fix, or before the first slot; weekends included)."""
    from ml import nextfix
    from ml import shadow_082 as sh

    best = None
    for ahead in (0, 1):
        d = pd.Timestamp((now + timedelta(days=ahead)).date())
        if d.dayofweek >= 5 or now >= nextfix._at(d, nextfix.IBJA_PM_PUBLISH_UTC):
            continue
        for slot, spec in enumerate(sh.ISSUES["PM"]):
            t = datetime.fromtimestamp(sh._slot_time(d, spec), UTC)
            if t <= now and (best is None or t > best[2]):
                best = (d, slot, t)
    return best


def p4_at_latest_slot(
    events: list, g: pd.Series, gvz: dict[str, float], now: datetime
) -> dict[str, Any] | None:
    """The shadow's own forecast for the latest PM slot, with the bar ends it used; None if it has none."""
    from ml import shadow_082 as sh

    where = latest_pm_slot(now)
    if where is None or g is None or len(g) == 0 or not gvz:
        return None
    d, slot, t = where
    known = [e for e in events if e[0] <= t]
    idx = pd.DatetimeIndex(g.index)
    ts = np.asarray((idx - pd.Timestamp("1970-01-01", tz="UTC")).total_seconds(), dtype=float)
    logp = np.log(g.to_numpy(float))
    slow, fast = sh.hourly_features(ts, logp)
    days = sorted(gvz)
    gts = np.array([sh.gvz_known_at(x) for x in days], float)
    gval = np.array([gvz[x] / 100.0 for x in days], float)
    o, inputs, _why = sh.open_origin(known, ts, logp, slow, fast, gts, gval, "PM", d, slot)
    if o is None:
        return None
    fc = sh.forecast_open(sh.resolved_origins(known, ts, logp, slow, fast, gts, gval), o)
    if fc is None:
        return None
    return {
        **fc,
        "issued_at": t,
        "target_day": d.strftime("%Y-%m-%d"),
        "last_fix": o["pl"],
        "last_fix_at": o["last_fix_at"],
        "inputs": inputs,
    }


def apply(
    out: dict, ctx: dict | None, now: datetime, lg: Any, data_dir: Path, gvz: dict | None = None
) -> dict:
    """``out`` with P4 as its point when P4 is promoted in this window, else ``out`` itself.

    ``ctx`` is ``ml.hourly_live.prepare``'s (fixes, bars, live record). Never raises."""
    window = str(out.get("mode"))
    if window not in PROMOTED_P4 or out.get("active") is not True:
        return out
    try:
        return _apply(out, ctx, window, now, lg, data_dir, gvz)
    except Exception as exc:
        logger.error("ADR 082 live path failed (%s); the current model stays live", exc)
        return out


def _apply(
    out: dict,
    ctx: dict | None,
    window: str,
    now: datetime,
    lg: Any,
    data_dir: Path,
    gvz: dict | None,
) -> dict:
    # A run that already holds because an input was not yet known holds everywhere.
    if ctx is None or ctx.get("failed") or out.get("reason") or lg.violations:
        return out
    st = evaluate(data_dir, window, build_folds(ctx["entries"], window), now)
    if st["demoted"] or not st["checked"]:
        return {**out, "p4": {"live": False, "reason": "demoted" if st["checked"] else "unchecked"}}
    if gvz is None:
        from ml import shadow_082 as sh

        gvz = sh.fetch_gvz({})
    fc = p4_at_latest_slot(ctx["events"], ctx["g"], gvz, now)
    if fc is None:
        return {**out, "p4": {"live": False, "reason": "no_input"}}
    if (
        out.get("target_kind") != "pm"
        or fc["last_fix_at"].strftime("%Y-%m-%d") != out["base_date"]
        or abs(float(fc["last_fix"]) - float(out["base"])) > 0.005
    ):  # the slot was issued before the fix the page now holds
        return {**out, "p4": {"live": False, "reason": "other_base_fix"}}
    bars = [i.known_at for i in fc["inputs"] if i.name.startswith("bar_")]
    # a bar that ended exactly at the slot counts as known there (ADR 081), hence the microsecond
    if len(bars) != 2 or not lg.check_bar_ends(
        fc["issued_at"] + timedelta(microseconds=1), bars, f"ADR 082 bars (live, {window})"
    ):
        return {**out, "p4": {"live": False, "reason": "leak_guard"}}
    pred = float(fc["p4_value"])
    old_half = float(out["half_width"])
    band = PROMOTED_BAND if PROMOTED_BAND and not st["band_demoted"] else None
    half = pred * float(fc[BAND_FIELD[band]]) if band else old_half
    if not (math.isfinite(pred) and pred > 0 and math.isfinite(half) and half > 0):
        return {**out, "p4": {"live": False, "reason": "not_finite"}}
    return {
        **out,
        "model_version": version(window),
        "pred": round(pred, 2),
        "half_width": round(half, 2),
        "p_up": None,  # P4 has a point only; its side is the sign of (P4 - the latest fix)
        "p4": {
            "live": True,
            "side": "up" if pred > out["base"] else "down" if pred < out["base"] else "unclear",
            "issued_at": fc["issued_at"].isoformat().replace("+00:00", "Z"),
            "base_at": fc["last_fix_at"].isoformat().replace("+00:00", "Z"),
            "target_day": fc["target_day"],
            "band": band,
            "replaced_half_width": round(old_half, 2),
        },
        # the hourly model's figure, if there was one, is no longer the one shown
        **({"hourly": {"live": False, "reason": "replaced_by_p4"}} if out.get("hourly") else {}),
        "leak_guard": lg.info(),
    }


# -- the live record ---------------------------------------------------------------------------


def record_decision(data_dir: Path, ctx: dict | None, fc: dict, now: datetime) -> None:
    """Add the P4 decision just published to the live record. Never raises."""
    p4 = fc.get("p4")
    if ctx is None or ctx.get("failed") or not isinstance(p4, dict) or p4.get("live") is not True:
        return
    try:
        from ml import hourly_live as hl

        entries = [
            *ctx["entries"],
            {
                "logged_at": now.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "window": record_window(fc["mode"]),
                "issued_at": p4["issued_at"],
                "base_at": p4["base_at"],
                "base_date": fc["base_date"],
                "base": float(fc["base"]),
                "target_kind": "pm",
                "target_day": p4["target_day"],
                "pred": float(fc["pred"]),
                "half_width": float(fc["half_width"]),
                "band": p4["band"],
                "replaced_half_width": float(p4["replaced_half_width"]),
                "target": None,
                "target_date": None,
            },
        ]
        hl.save_record(data_dir, entries)
    except Exception as exc:
        logger.error("ADR 082 live decision not saved (%s); the forecast is unaffected", exc)


def build_folds(entries: list[dict], window: str) -> list[dict]:
    """One fold per base fix: the latest resolved P4 decision published in ``window``."""
    latest: dict[str, tuple[str, dict[str, Any]]] = {}
    for e in entries:
        if e.get("window") != record_window(window) or e.get("target") is None:
            continue
        if e.get("target_date") != e["target_day"]:
            continue  # that day had no fix (a holiday): void, as in the shadow, never scored later
        base, target, pred = float(e["base"]), float(e["target"]), float(e["pred"])
        half, old = float(e["half_width"]), float(e["replaced_half_width"])
        if not (
            min(base, target, pred, half, old) > 0
            and math.isfinite(base + target + pred + half + old)
        ):
            raise ValueError("malformed P4 live entry")  # the monitor fails closed
        fold = {
            "d0": str(e["base_date"]),
            "pm0": base,
            "pm1": target,
            "ret": math.log(pred / base),
            "p_up": 1.0 if pred > base else 0.0 if pred < base else 0.5,
            "retro": False,
            "pred": pred,
            "half_width": half,
            "replaced_half_width": old,
            "band": e.get("band"),
        }
        key, logged = str(e["base_at"]), str(e["logged_at"])
        if key not in latest or logged > latest[key][0]:
            latest[key] = (logged, fold)
    return sorted((f for _, f in latest.values()), key=lambda f: f["d0"])


# -- demotion ----------------------------------------------------------------------------------


def band_breach(folds: list[dict]) -> dict[str, Any]:
    """ADR 082's 30-day check on the last 30 live days that showed the promoted band. Not judged below 30
    days. It alerts and never demotes (``BAND_30D_RULE``)."""
    return window_breach(band_days(folds))


def band_days(folds: list[dict]) -> list[dict[str, float | None]]:
    """The live days that showed the band promoted NOW, as ``ml.band_monitor.status`` reads them:
    fractions of P4's price, because the headline range is published as price +/- half-width."""
    return [
        {
            "err": f["pm1"] / f["pred"] - 1.0,
            "half": f["half_width"] / f["pred"],
            "replaced_half": f["replaced_half_width"] / f["pred"],
        }
        for f in folds
        if PROMOTED_BAND is not None and f.get("band") == PROMOTED_BAND
    ]


def window_breach(days: list[dict[str, Any]]) -> dict[str, Any]:
    """ADR 082's rolling 30-day check, an ALERT (``BAND_30D_RULE``). Days without a known replaced band count
    for the coverage only."""
    w = days[-BAND_DAYS:]
    if len(w) < BAND_DAYS:
        return {"breach": False, "n": len(w), "reason": "too few days"}
    cov = sum(abs(d["err"]) <= d["half"] for d in w) / len(w)
    known = [d for d in w if d["replaced_half"] is not None]
    ratio = (
        sum(d["half"] for d in known) / sum(d["replaced_half"] for d in known) if known else None
    )
    lo, hi = BAND_COVERAGE
    return {
        "breach": bool(cov < lo or cov > hi or (ratio is not None and ratio > BAND_WIDTH_RATIO)),
        "n": len(w),
        "coverage": cov,
        "width_ratio": ratio,
    }


def band_status(days: list[dict[str, Any]]) -> dict[str, Any]:
    """The band's one demotion check, in the shape ``ml.demotion.apply_status`` folds into a sticky state,
    and the 30-day check beside it, which can only alert."""
    from ml import band_monitor as bm

    live, rolling = bm.status(days), window_breach(days)
    demote = {"band_live": live["breach"]}
    return {
        "demote": demote,
        "band_live": live,
        "band_30d": rolling,
        "demote_any": any(demote.values()),
    }


def _alert_30d(rolling: dict[str, Any], before: Any, iso_now: str) -> dict[str, Any] | None:
    """What the daily summary says about the 30-day check: None while it is quiet (it is not sticky)."""
    if not rolling["breach"]:
        return None
    ratio = rolling["width_ratio"]
    since = before.get("since") if isinstance(before, dict) else None
    return {
        "since": since or iso_now,
        "n": rolling["n"],
        "held": round(rolling["coverage"] * rolling["n"]),
        "too_wide": bool(ratio is not None and ratio > BAND_WIDTH_RATIO),
    }


def _fold_state(data_dir: Path, name: str, status: dict[str, Any], iso_now: str) -> bool:
    """Fold ``status`` into the sticky state file of ``name``; True when it is demoted."""
    from ml import demotion as dm
    from ml import nextfix

    path = data_dir / nextfix.demotion_state_file(name)
    state = dm.load_state(path, name)
    if state.get("unreadable"):  # never overwrite an unreadable original
        raise ValueError(f"{path.name} is unreadable")
    before = state.get("alert_30d")
    state, _new = dm.apply_status(state, status, iso_now)
    if "band_30d" in status:
        state["alert_30d"] = _alert_30d(status["band_30d"], before, iso_now)
    dm.save_state(path, state)
    return bool(state["demoted"])


def evaluate(data_dir: Path, window: str, folds: list[dict], now: datetime) -> dict[str, Any]:
    """P4's and the band's sticky demotion state for one window. Never raises; any failure returns
    ``checked`` False, and the caller then keeps the current live model."""
    from ml import demotion as dm
    from ml import live_monitor as lmon

    try:
        iso_now = now.astimezone(UTC).isoformat()
        hits = [abs(f["pm1"] - f["pred"]) <= f["half_width"] for f in folds]
        point = dm.demotion_status(folds, hits, live=lmon.error_status(folds))
        band = band_status(band_days(folds))
        demoted = _fold_state(data_dir, version(window), point, iso_now)
        if (
            demoted
        ):  # P4 is off in this window, so its band is not shown there: nothing to alert about
            band["band_30d"] = {**band["band_30d"], "breach": False}
        return {
            "checked": True,
            "demoted": demoted,
            "band_demoted": _fold_state(data_dir, f"adr082_band_{window}", band, iso_now),
            "n_live": len(folds),
        }
    except Exception as exc:
        logger.error("ADR 082 live monitor failed (%s); the current model stays live", exc)
        return {"checked": False, "demoted": True, "band_demoted": True, "n_live": len(folds)}


# -- the narrowing card's source ---------------------------------------------------------------


def replaced_half_by_target(folds: list[dict]) -> dict[str, float]:
    """The live P3 band's half-width in ln price, per target PM day: the band the look compares with
    (``scripts/look_adr082.live_band_by_target``; a test pins the two equal). Targets of live folds only;
    the quantile uses every earlier fold, as the page does."""
    from ml import nextfix

    out: dict[str, float] = {}
    ordered = sorted(folds, key=lambda f: f["d0"])
    for i, f in enumerate(ordered):
        q = nextfix.conformal_q(ordered[:i])
        if q is None or not f.get("vol", 0) > 0 or f.get("retro") is not False or not f.get("d1"):
            continue
        centre, half = math.exp(f["ret"]), q * f["vol"]
        if half < centre:
            out[str(f["d1"])[:10]] = 0.5 * math.log((centre + half) / (centre - half))
    return out


def evaluate_card(data_dir: Path, days: list[dict[str, Any]], now: datetime) -> bool:
    """True when the band may be shown on the card. Its own sticky state; any failure is False."""
    try:
        iso_now = now.astimezone(UTC).isoformat()
        return not _fold_state(data_dir, "adr082_band_card", band_status(days), iso_now)
    except Exception as exc:
        logger.error("ADR 082 card monitor failed (%s); the card is not shown", exc)
        return False


def narrowing_source(
    rec: dict[str, Any], now: datetime, promoted_on: str, data_dir: Path, p3_folds: list[dict]
) -> dict[str, Any] | None:
    """``_narrowing_source``, never raising: an error is None, and the caller then removes the file."""
    if PROMOTED_BAND is None:
        return None
    try:
        return _narrowing_source(rec, now, promoted_on, data_dir, p3_folds)
    except Exception as exc:
        logger.error("ADR 082 card source failed (%s); the card is not shown", exc)
        return None


def _narrowing_source(
    rec: dict[str, Any], now: datetime, promoted_on: str, data_dir: Path, p3_folds: list[dict]
) -> dict[str, Any] | None:
    """``data/narrowing_source.json`` (ml/narrowing_block.py) from the shadow record, for the promoted
    band and the next PM fix (the only target the band look scored). None while no band is promoted,
    and once the band is demoted: the caller then removes the file.

    ``promoted_on`` (YYYY-MM-DD): only target days from then on count as days shown live. ``p3_folds``:
    P3's record, for the width of the band it is compared with. ``centre`` (P4's value) is left out until
    P4 is promoted in both windows, because one card spans both."""
    from ml import nextfix
    from ml import shadow_082 as sh

    if PROMOTED_BAND is None:
        return None
    half_key = BAND_FIELD[PROMOTED_BAND]
    pm = [e for e in rec["entries"] if e["kind"] == "PM" and not e["void"]]

    def span(e: dict[str, Any]) -> dict[str, float]:
        c = float(e["p4_value"])
        h = float(e[half_key])
        shown = {"centre": c} if PROMOTED_P4.issuperset(P4_WINDOWS) else {}
        return {"lo": c * math.exp(-h), "hi": c * math.exp(h), **shown}

    ahead = [e for e in pm if e["target"] is None and _parse(e["target_fix_at"]) > now]
    if ahead:
        fix_at = min(_parse(e["target_fix_at"]) for e in ahead)
    else:
        d = pd.Timestamp(now.date())
        while d.dayofweek >= 5 or nextfix._at(d, nextfix.IBJA_PM_PUBLISH_UTC) <= now:
            d += pd.Timedelta(days=1)
        fix_at = nextfix._at(d, nextfix.IBJA_PM_PUBLISH_UTC)
    slots = sorted(
        (
            {"issue_at": e["issued_for"], **span(e)}
            for e in ahead
            if _parse(e["target_fix_at"]) == fix_at
        ),
        key=lambda s: s["issue_at"],
    )
    issue_times = [
        datetime.fromtimestamp(sh._slot_time(pd.Timestamp(fix_at.date()), s), UTC)
        for s in sh.ISSUES["PM"]
    ]
    nxt = next((t for t in issue_times if t > now), None)
    last_shown: dict[str, dict[str, Any]] = {}
    for e in sorted(pm, key=lambda x: x["issued_for"]):
        if e["target"] is not None and e["target_date"] >= promoted_on:
            last_shown[e["target_date"]] = e
    replaced = replaced_half_by_target(p3_folds)
    if last_shown and not replaced:  # an unreadable P3 record would silently skip the width check
        raise ValueError("no replaced band is known for any card day")
    days = [
        {
            "err": math.log(float(e["target"]) / float(e["p4_value"])),
            "half": float(e[half_key]),
            "replaced_half": replaced.get(day),
        }
        for day, e in sorted(last_shown.items())
    ]
    if not evaluate_card(data_dir, days, now):
        return None
    return {
        "band": PROMOTED_BAND,
        "target_kind": "pm",
        "target_fix_at": fix_at.isoformat().replace("+00:00", "Z"),
        "slots": slots,
        "next_issue_at": nxt.isoformat().replace("+00:00", "Z") if nxt else None,
        "live_days": [
            {**{k: span(e)[k] for k in ("lo", "hi")}, "fix": float(e["target"])}
            for _, e in sorted(last_shown.items())
        ],
    }


def publish_card(data_dir: Path, now: datetime, flags_js: str | None = None) -> bool:
    """Put the promoted band's card block into ``forecast.json``, or take it out. True when it is in.

    Runs after the shadow writer, so the card has the slot just issued; ``ml.inference`` ran earlier in the
    same run and wrote the forecast without it. No other key of the forecast changes. While no band is
    promoted nothing is read or written. The source, which holds raw official rates, stays in memory: only
    the block the page reads (ranges, and k of n days) is published. Any problem means no card."""
    if PROMOTED_BAND is None or PROMOTED_BAND_ON is None:
        return False
    from ml import narrowing_block as nb
    from ml import nextfix
    from ml import shadow_082 as sh
    from ml.demotion import atomic_write_text

    path = data_dir / "forecast.json"
    old = json.loads(path.read_text(encoding="utf-8"))
    fc = {k: v for k, v in old.items() if k != "narrowing"}
    try:
        flags = nb.FLAGS_JS.read_text(encoding="utf-8") if flags_js is None else flags_js
        if nb.flag_on(flags):
            rec = sh.load_record(data_dir / sh.SHADOW_PATH.name)
            folds = nextfix.load_oos(data_dir / nextfix.P3_OOS_PATH.name)
            src = narrowing_source(rec, now, PROMOTED_BAND_ON, data_dir, folds)
            block = nb.build(src, now) if src is not None else None
            if block is not None:
                fc["narrowing"] = block
    except Exception as exc:
        logger.error("ADR 082 card not published (%s)", exc)
    if fc != old:
        atomic_write_text(path, json.dumps(fc, indent=2) + "\n")
    logger.info("ADR 082 card: %s", "published" if "narrowing" in fc else "not shown")
    return "narrowing" in fc


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    publish_card(Path(__file__).resolve().parent.parent / "data", datetime.now(UTC))


if __name__ == "__main__":
    main()
