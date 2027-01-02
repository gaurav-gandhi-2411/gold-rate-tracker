"""ml.hourly_live -- ADR 083: the hourly world-price model, beta 0.5, LIVE in the two hold windows.

GG decided on 2026-12-14 (after ADR 077's look, run 49263228741) to replace "hold the latest fix" with
the hourly pass-through in ``after_morning_rate`` and ``after_afternoon_rate``. ``after_us_close`` is
P3's window and is not touched here.

    forecast = last fix x (G(latest hourly bar) / G(bar at the last fix time)) ** 0.5

It is computed by ``ml.nextfix_intraday.forecast_at``, the very function that built the shadow entries
ADR 077's look scored, so the live number and the scored number cannot differ. No parameter is fitted.
The range is unchanged: the hold band of the window (``ml.nextfix.flat_record``), until a band passes
its own promotion rule.

Safety, all of it failing CLOSED to the hold figure (the page and the record say which):

* ADR 073 runtime leak guard: both hourly bars must have ended strictly before the decision moment;
* ADR 068 demotion rules plus ADR 075's live-only error check, per window, on this model's OWN live
  record (``data/hourly_live_record.json``, written only for forecasts that were published live);
* demotion is sticky (``data/model_demotion_state__<version>.json``, loaded fail-closed);
* any failure here (missing bars, an unreadable record, the monitor raising) means hold.

From ``SHOWN_FROM`` on a decision counts only if the page carried it (ADR 091). It is saved with ``shown`` None and
settled against data/forecast.json: after that file is written (``confirm_shown``) and again at the next run. A
decision the page never carried stays in the file with ``shown`` False and is left out of the live record.

This module reads the world-price bars and the IBJA fixes and writes only its own record and its own
two demotion state files. It never touches the champion files or P3's record.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

BETA = 0.5  # ADR 077, fixed before the look; nothing is fitted
RECORD_FILE = "hourly_live_record.json"  # encrypted like the other model records (ADR 060)
RECORD_KEEP_DAYS = 400
SHOWN_FROM = (
    "2027-01-06"  # first decision day that counts only if the page carried it (GG, 2027-01-01)
)
MIN_DAYS_SHOWN = 10  # same floor as the page's and the digest's live range line
WINDOWS: dict[str, dict[str, str]] = {
    "after_morning_rate": {
        "label": "morning",
        "version": "hourly_pass_through_am_to_pm",
        "base_kind": "am",
        "target_kind": "pm",
        "pairs": "am_to_pm",
    },
    "after_afternoon_rate": {
        "label": "afternoon",
        "version": "hourly_pass_through_pm_to_am",
        "base_kind": "pm",
        "target_kind": "am",
        "pairs": "pm_to_am",
    },
}
VERSIONS = {w["version"] for w in WINDOWS.values()}


def is_live_version(model_version: object) -> bool:
    """True for the model_version of a forecast this module produced."""
    return model_version in VERSIONS


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(UTC)


# -- the forecast ------------------------------------------------------------------------------


def _in_window(events: list, now: datetime, window: str) -> bool:
    """True when ``now`` is inside ``window`` by the same definition the shadow uses (bars not
    needed): after the morning fix, or after the afternoon fix and before the US close."""
    from ml import nextfix_intraday as ni

    past = [e for e in events if e[0] <= now]
    if not past:
        return False
    _t, kind, d, _v = past[-1]
    return ni._window(kind, d, now) == window


def pass_through(
    events: list, g: pd.Series, now: datetime, window: str, base: float, base_date: str
) -> dict[str, Any] | None:
    """The beta 0.5 forecast of the shadow's own function, or None when it does not apply.

    None (the caller holds) when: there are no usable bars within the bar-gap limit, the latest fix
    ``forecast_at`` sees is not the one the page holds (different date or value), or the instant
    belongs to another window (``after_us_close`` is P3's)."""
    from ml import nextfix_intraday as ni

    w = WINDOWS[window]
    fc = ni.forecast_at(events, g, now)
    if fc is None or fc["window"] != window or fc["base_kind"] != w["base_kind"]:
        return None
    if fc["base_date"] != base_date or abs(float(fc["base"]) - float(base)) > 0.005:
        return None  # two readings of the latest fix disagree: never guess which is right
    pred = float(fc["pred"][f"beta_{BETA}"])
    if not (math.isfinite(pred) and pred > 0):
        return None
    return {
        "pred": round(pred, 2),
        "x_since_fix": float(fc["x_since_fix"]),
        "hours_since_fix": float(fc["hours_since_fix"]),
        "g_fix_bar_end": fc["g_fix_bar_end"],
        "g_now_bar_end": fc["g_now_bar_end"],
        "base_at": fc["base_at"],
    }


MAX_HOURS_SINCE_FIX = 12.0  # the model was scored within ~11 h of a fix; a stale fix holds


def apply(out: dict, ctx: dict | None, mode: str | None, now: datetime, lg: Any) -> dict:
    """Turn a hold forecast of a hold window into the live pass-through, or leave it as it is.

    ``ctx`` comes from ``prepare``. Every non-happy path returns ``out`` unchanged plus an ``hourly``
    block saying why (``live`` False); the hold figure and band are then exactly the old ones. Never
    raises: an unexpected error returns ``out`` as the hold figure (a raise here would pause the whole
    next-fix block, which is worse than holding)."""
    try:
        return _apply(out, ctx, mode, now, lg)
    except Exception as exc:
        logger.error("hourly live apply failed (%s); holding the latest fix", exc)
        return out


def _apply(out: dict, ctx: dict | None, mode: str | None, now: datetime, lg: Any) -> dict:
    if mode is None or mode not in WINDOWS or ctx is None:
        return out
    # Only a plain hold of THIS window is replaced: not an inactive forecast, and not one already
    # held for a reason (a leak-guard violation earlier in the run means the run holds everywhere).
    if (
        out.get("active") is not True
        or out.get("reason")
        or not str(out.get("model_version", "")).startswith("hold_latest_fix_")
    ):
        return out
    events = ctx.get("events")
    if events is not None and not _in_window(events, now, mode):
        return out  # e.g. after the US close with P3 held: that window is P3's, left byte-identical
    if ctx.get("failed"):
        return {**out, "hourly": {"live": False, "reason": "monitor_failed"}}
    st = ctx["windows"].get(mode) or {}
    if st.get("demoted") or not st.get("checked"):
        return {
            **out,
            "hourly": {"live": False, "reason": "demoted" if st.get("demoted") else "unchecked"},
        }
    hp = pass_through(ctx["events"], ctx["g"], now, mode, out["base"], out["base_date"])
    if hp is None:
        return {**out, "hourly": {"live": False, "reason": "no_hourly_input"}}
    if hp["hours_since_fix"] > MAX_HOURS_SINCE_FIX:
        return {**out, "hourly": {"live": False, "reason": "stale_fix"}}
    ends = [pd.Timestamp(hp["g_fix_bar_end"]), pd.Timestamp(hp["g_now_bar_end"])]
    if not lg.check_bar_ends(now, ends, f"hourly bars (live, {mode})"):
        return {
            **out,
            "reason": "leak_guard",
            "leak_guard": lg.info(),
            "hourly": {"live": False, "reason": "leak_guard"},
        }
    new = dict(out)
    new.update(
        leak_guard=lg.info(),
        model_version=WINDOWS[mode]["version"],
        pred=hp["pred"],
        hourly={
            "live": True,
            "beta": BETA,
            "x_since_fix": round(hp["x_since_fix"], 6),
            "hours_since_fix": hp["hours_since_fix"],
            "g_fix_bar_end": hp["g_fix_bar_end"],
            "g_now_bar_end": hp["g_now_bar_end"],
            "base_at": hp["base_at"],
        },
    )
    return new


# -- the live record ---------------------------------------------------------------------------


def load_record(data_dir: Path) -> list[dict]:
    """The live decisions, oldest first. A missing file is an empty record; an unreadable one raises
    (the caller fails closed to hold, and the file is not overwritten)."""
    path = data_dir / RECORD_FILE
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError(f"{RECORD_FILE} is not a record object")
    return [e for e in data["entries"] if isinstance(e, dict)]


def save_record(data_dir: Path, entries: list[dict]) -> None:
    from ml.demotion import atomic_write_text

    payload = {
        "schema_version": 1,
        "note": "ADR 083: decisions the live hourly model published (never shadow or replayed ones).",
        "entries": entries,
    }
    atomic_write_text(data_dir / RECORD_FILE, json.dumps(payload, indent=1) + "\n")


def resolve(entries: list[dict], events: list) -> list[dict]:
    """Fill in ``target`` / ``target_date`` for decisions whose next fix is now published. Pure: a new
    list is returned. A decision logged at or after its own target's publication is never resolved
    (the answer was already out, so it was not a forecast)."""
    from ml import nextfix_intraday as ni

    out = []
    for e in entries:
        e = dict(e)
        if e.get("target") is None:
            try:
                nx = ni.next_fix_after(events, _parse(e["base_at"]), e["target_kind"])
                if nx is not None and _parse(e["logged_at"]) < nx[0]:
                    e["target"] = round(float(nx[3]), 2)
                    e["target_date"] = nx[2].strftime("%Y-%m-%d")
            except (KeyError, TypeError, ValueError):
                pass  # a malformed entry stays unresolved: it is no record, and no reason to hold all
        out.append(e)
    return out


def settle_shown(entries: list[dict], page: Any) -> list[dict]:
    """Decide every decision still waiting: shown is True when ``page`` (data/forecast.json) carries that very
    forecast, else False. Pure. Decisions from before ``SHOWN_FROM`` have no ``shown`` key and are not touched.
    A page that could not be read (None) decides nothing: they go on waiting, and waiting does not count."""
    if page is None:
        return entries
    nf = page.get("next_fix") if isinstance(page, dict) else None
    on = None
    if isinstance(nf, dict) and nf.get("active") is True:
        on = (nf.get("mode"), nf.get("base_date"), nf.get("predicted_ibja"))
    return [
        {**e, "shown": on == (e.get("window"), e.get("base_date"), e.get("pred"))}
        if "shown" in e and e["shown"] is None
        else e
        for e in entries
    ]


def confirm_shown(data_dir: Path) -> None:
    """After forecast.json is written. Never raises; what is missed here is settled by the next run."""
    try:
        from ml import nextfix

        loaded = load_record(data_dir)
        entries = settle_shown(loaded, nextfix._page(data_dir))
        if entries != loaded:
            save_record(data_dir, entries)
    except Exception as exc:
        logger.error(
            "daytime forecast not confirmed (%s); the next run settles it", type(exc).__name__
        )


def append_decision(entries: list[dict], fc: dict, now: datetime) -> list[dict]:
    """Add this run's published live decision (once per window and instant), prune very old ones."""
    h = fc.get("hourly")
    if (
        not isinstance(h, dict)
        or h.get("live") is not True
        or not is_live_version(fc["model_version"])
    ):
        return entries
    keep_from = _iso(now - timedelta(days=RECORD_KEEP_DAYS))
    out = [e for e in entries if str(e.get("logged_at", "")) >= keep_from]
    logged = _iso(now)
    window = fc["mode"]
    if any(e.get("logged_at") == logged and e.get("window") == window for e in out):
        return out
    out.append(
        {
            "logged_at": logged,
            "window": window,
            "base_at": h["base_at"],
            "base_date": fc["base_date"],
            "base": float(fc["base"]),
            "target_kind": fc["target_kind"],
            "x_since_fix": float(h["x_since_fix"]),
            "pred": float(fc["pred"]),
            "half_width": float(fc["half_width"]),
            "target": None,
            "target_date": None,
            **({"shown": None} if str(fc["base_date"]) >= SHOWN_FROM else {}),
        }
    )
    return out


def build_folds(entries: list[dict], window: str, saved: bool = False) -> list[dict]:
    """One fold per base fix of ``window``: its latest RESOLVED live decision. ``retro`` is False for
    every fold (they were all published live), which is what ADR 075's monitor counts. ``saved``: every
    decision saved, also those the page never carried (the series kept for comparison, ADR 091)."""
    latest: dict[str, tuple[str, dict[str, Any]]] = {}
    for e in entries:
        if e.get("window") != window or e.get("target") is None:
            continue
        if not saved and "shown" in e and e["shown"] is not True:
            continue
        try:  # every field is read here: a malformed entry is no record, never repaired or guessed
            ret = BETA * float(e["x_since_fix"])
            fold: dict[str, Any] = {
                "d0": str(e["base_date"]),
                "pm0": float(e["base"]),
                "pm1": float(e["target"]),
                "ret": ret,
                "p_up": 1.0 if ret > 0 else (0.0 if ret < 0 else 0.5),
                "retro": False,
                "pred": float(e["pred"]),
                "half_width": float(e["half_width"]),
            }
            key, logged = str(e["base_at"]), str(e["logged_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(math.isfinite(fold[k]) for k in ("pm0", "pm1", "ret", "pred", "half_width")):
            continue
        if not (fold["pm0"] > 0 and fold["pm1"] > 0):
            continue
        if key not in latest or logged > latest[key][0]:
            latest[key] = (logged, fold)
    return sorted((f for _, f in latest.values()), key=lambda f: f["d0"])


def range_hits(folds: list[dict]) -> list[bool]:
    """Per fold: did the published fix land inside the range that was SHOWN (pred +- half_width)?"""
    return [abs(f["pm1"] - f["pred"]) <= f["half_width"] for f in folds]


# -- demotion, per window ----------------------------------------------------------------------


def evaluate(data_dir: Path, window: str, folds: list[dict], now: datetime) -> dict[str, Any]:
    """ADR 068's rules and ADR 075's live-only error check on one window's own record; keeps the
    window's sticky state file. Never raises: FAILS CLOSED (``demoted`` True, ``checked`` False,
    nothing written) so a broken monitor shows the hold figure, as ``ml.nextfix._demotion`` does."""
    from ml import demotion as dm
    from ml import live_monitor as lmon
    from ml import nextfix

    version = WINDOWS[window]["version"]
    path = data_dir / nextfix.demotion_state_file(version)
    iso_now = now.astimezone(UTC).isoformat()
    state: dict = {}
    try:
        state = dm.load_state(path, version)
        hits = range_hits(folds)
        err = lmon.error_status(folds)
        cov = lmon.coverage_status(hits)
        status = dm.demotion_status(folds, hits, live=err)
        keep_file = bool(state.get("unreadable"))  # never overwrite an unreadable original
        state, newly = dm.apply_status(state, status, iso_now)
        if not keep_file:
            state.pop("unreadable", None)
            dm.save_state(path, state)
    except Exception as exc:
        logger.error("hourly live monitor failed for %s (%s); failing closed to hold", window, exc)
        prior = state.get("reasons") if state.get("demoted") else None
        reasons = [{"rule": "monitor_failed", "error": type(exc).__name__}]
        if isinstance(prior, list):
            reasons += [r for r in prior if isinstance(r, dict)]
        return {
            "demoted": True,
            "checked": False,
            "since": state.get("since") if state.get("demoted") else iso_now,
            "reasons": reasons,
            "newly_demoted": False,
            "n_live": len(folds),
        }
    n = len(hits)
    return {
        "demoted": bool(state["demoted"]),
        "checked": True,
        "since": state["since"],
        "reasons": state["reasons"],
        "newly_demoted": newly,
        "n_live": len(folds),
        "error_breach": bool(err.get("breach")),
        "coverage_n_live": n,
        "coverage_live": (sum(hits) / n) if n else None,
        "coverage_alert": bool(cov.get("breach")),
        "rules_breaching_now": [k for k, v in status["demote"].items() if v],
    }


def prepare(data_dir: Path, full: pd.DataFrame, bars: pd.Series | None, now: datetime) -> dict:
    """Everything ``apply`` needs for this run: the fixes, the bars, each window's own record read and
    its demotion state updated. Never raises: on any failure ``failed`` is True and every window holds."""
    events = None
    try:
        from ml import nextfix

        events = nextfix.fix_events(full)
        loaded = load_record(data_dir)
        settled = settle_shown(loaded, nextfix._page(data_dir))
        unseen = [
            str(e.get("base_date"))
            for was, e in zip(loaded, settled, strict=True)
            if e.get("shown") is False and was.get("shown") is None
        ]
        if unseen:  # dates only
            logger.warning("daytime forecasts the page never carried: %s", ", ".join(unseen))
        entries = resolve(settled, events)
        windows = {w: evaluate(data_dir, w, build_folds(entries, w), now) for w in WINDOWS}
        g = bars if bars is not None else pd.Series(dtype=float)
        return {
            "failed": False,
            "events": events,
            "g": g,
            "entries": entries,
            "loaded": loaded,
            "windows": windows,
        }
    except Exception as exc:
        logger.error("hourly live path failed (%s); every window holds the latest fix", exc)
        return {"failed": True, "events": events}


def record_decision(data_dir: Path, ctx: dict | None, fc: dict, now: datetime) -> None:
    """Persist the live decision just published (if any) with the targets that resolved since. Never
    raises: a failed write loses one record row, never the forecast."""
    if ctx is None or ctx.get("failed"):
        return
    try:
        entries = append_decision(ctx["entries"], fc, now)
        if entries != ctx.get("loaded"):  # nothing new and nothing resolved: leave the file alone
            save_record(data_dir, entries)
    except Exception as exc:
        logger.error("hourly live record not saved (%s); the published forecast is unaffected", exc)


def public_block(ctx: dict | None, mode: str | None, now: datetime) -> dict | None:
    """The small public summary for ``forecast.json`` (counts and flags, no prices), or None outside
    the two windows so the ``after_us_close`` block stays exactly what it was."""
    if mode is None or mode not in WINDOWS or ctx is None:
        return None
    events = ctx.get("events")
    if events is not None and not _in_window(events, now, mode):
        return None
    if ctx.get("failed"):
        return {"live": False, "reason": "monitor_failed"}
    st = ctx["windows"].get(mode) or {}
    return {
        "window": mode,
        "demoted": bool(st.get("demoted")),
        "since": st.get("since"),
        "reasons": st.get("reasons", []),
        "checked": bool(st.get("checked")),
        "n_live": st.get("n_live"),
        "coverage_n_live": st.get("coverage_n_live"),
        "coverage_live": st.get("coverage_live"),
        "error_breach": bool(st.get("error_breach")),
        "coverage_alert": bool(st.get("coverage_alert")),
    }
