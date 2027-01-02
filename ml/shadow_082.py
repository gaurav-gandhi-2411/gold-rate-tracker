"""ml.shadow_082 -- ADR 082: the forward shadow of the anchored forecast P4 and its premium-aware bands.

Shadow only. Nothing here reaches the live forecast file, the page, or any live model: the record is written to its
own encrypted file (ADR 060 registry) and is read by nobody before its look (tests/test_adr082_effect_guard.py).
The frozen definitions (hash in ml/experiment_family_082.py) are ADR 081's, restated as parameters:

  P4    centre ln(pF_hat / pL) = beta x W_pre, beta = least squares through the origin of y on W_pre over the last
        120 resolved origins of the same fix (>= 40), clipped to [0, 1.5]
  E3c   half-width q_E x sigma x sqrt(hours), sigma = max(slow, fast, GVZ-hourly), q_E the 80% rank quantile of
        |e| / (sigma sqrt(hours)) over the last 60 resolved origins of the same hours-to-fix bucket (>= 20)
  R4c   half-width k x q_R x sqrt(sigma^2 hours + s_R^2), s_R^2 = EWMA (half-life 10 fixes of the same kind) of R^2,
        q_R the same rank quantile of |e| / sqrt(sigma^2 hours + s_R^2); k = the constant of ADR 082 (R4 over-covered)

An entry is created for an issue slot S (ADR 081's issue times) by the first run within 90 minutes after S, only
if the target fix is still unpublished, using inputs known at S. History is rebuilt from the IBJA record and the hourly
bars on every run (the log is never an input to a later entry). tests/test_shadow_082.py pins this module to the
ADR 081 backtest functions on synthetic data (same beta, same half-widths for the same origin).
"""

from __future__ import annotations

import bisect
import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml import nextfix, nextfix_intraday
from ml.experiment_family_082 import RULE, RULE_SHA256, rule_hash
from ml.leak_guard import KnownInput, find_leaks

logger = logging.getLogger(__name__)

DATA_DIR = nextfix.DATA_DIR
SHADOW_PATH = DATA_DIR / "adr082_shadow.json"
P = RULE["params"]
ISSUES: dict[str, list[tuple[int, int, int]]] = {
    k: [tuple(s) for s in v] for k, v in P["issues"].items()
}
BUCKETS: tuple[tuple[str, float, float], ...] = tuple(tuple(b) for b in P["buckets"])
MAX_HOURS, MAX_STALE_H = float(P["max_hours"]), float(P["max_stale_h"])
HL_SLOW, HL_FAST = int(P["hl_slow"]), int(P["hl_fast"])
GVZ_HOURLY_DIV = math.sqrt(252) * math.sqrt(23)
BETA_WINDOW, BETA_MIN, BETA_MAX = int(P["beta_window"]), int(P["beta_min"]), float(P["beta_max"])
CONF_WINDOW, CONF_MIN = int(P["conf_window"]), int(P["conf_min"])
SR_HALF_LIFE, MIN_SR_FIXES = int(P["sr_half_life"]), int(P["min_sr_fixes"])
NOMINAL = float(P["nominal"])
K_R4C = {k: float(v) for k, v in P["k_r4c"].items()}
LATENESS = timedelta(minutes=int(P["slot_lateness_minutes"]))
REGISTERED_FROM = datetime.fromisoformat(RULE["registered_from"].replace("Z", "+00:00"))
VOID_AFTER = timedelta(
    days=5
)  # a target fix never published within 5 days (a holiday) voids its entries


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def bucket_of(hours: float) -> str | None:
    for name, lo, hi in BUCKETS:
        if (lo <= hours <= hi) if name == BUCKETS[0][0] else (lo < hours <= hi):
            return name
    return None


def ewma_valid(r: np.ndarray, valid: np.ndarray, half_life: float) -> np.ndarray:
    """EWMA volatility over VALID bar returns only; nan until 20 valid returns (the ADR 080 estimator)."""
    lam = 0.5 ** (1.0 / half_life)
    out = np.full(len(r), np.nan)
    var = 0.0
    n_valid = 0
    seed: list[float] = []
    for i, x in enumerate(r):
        if valid[i]:
            n_valid += 1
            if n_valid <= 20:
                seed.append(x * x)
                var = float(np.mean(seed))
            else:
                var = lam * var + (1 - lam) * x * x
        if n_valid >= 20:
            out[i] = math.sqrt(var)
    return out


def hourly_features(known_ts: np.ndarray, logp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    r = np.diff(logp, prepend=logp[0])
    dt_h = np.diff(known_ts, prepend=known_ts[0]) / 3600
    valid = (dt_h > 0) & (dt_h <= MAX_STALE_H)
    valid[0] = False
    return ewma_valid(r, valid, HL_SLOW), ewma_valid(r, valid, HL_FAST)


def _bar(known_ts: np.ndarray, t: float) -> int | None:
    j = int(np.searchsorted(known_ts, t, side="right")) - 1
    if j < 0 or (t - known_ts[j]) / 3600 > MAX_STALE_H:
        return None
    return j


def _slot_time(d: pd.Timestamp, slot: tuple[int, int, int]) -> float:
    off, ih, im = slot
    day = d.to_pydatetime() + timedelta(days=off)
    return datetime(day.year, day.month, day.day, ih, im, tzinfo=UTC).timestamp()


def resolved_origins(
    events: list,
    known_ts: np.ndarray,
    logp: np.ndarray,
    slow: np.ndarray,
    fast: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,
) -> list[dict[str, Any]]:
    """Every (published target fix, issue slot) with its known-at features: ADR 081's origins."""
    times = [e[0].timestamp() for e in events]
    out: list[dict[str, Any]] = []
    for ft_dt, kind, d, value in events:
        key = kind.upper()
        ft = ft_dt.timestamp()
        jf = _bar(known_ts, ft)
        if jf is None:
            continue
        for slot, spec in enumerate(ISSUES[key]):
            t = _slot_time(d, spec)
            hours = (ft - t) / 3600
            b = bucket_of(hours)
            if b is None or hours > MAX_HOURS:
                continue
            i = bisect.bisect_right(times, t) - 1
            if i < 0 or times[i] >= ft:
                continue
            lt, _, _, pl = events[i]
            ji, jl = _bar(known_ts, t), _bar(known_ts, lt.timestamp())
            if ji is None or jl is None or jf <= ji or pl <= 0 or value <= 0:
                continue
            if not (np.isfinite(slow[ji]) and np.isfinite(fast[ji])):
                continue
            gk = int(np.searchsorted(gvz_ts, t, side="right")) - 1
            if gk < 0:
                continue
            y = math.log(value / pl)
            wpre = float(logp[ji] - logp[jl])
            wpost = float(logp[jf] - logp[ji])
            out.append(
                {
                    "t": t,
                    "ft": ft,
                    "fix": key,
                    "slot": slot,
                    "bucket": b,
                    "hours": hours,
                    "pl": pl,
                    "pf": value,
                    "y": y,
                    "wpre": wpre,
                    "wpost": wpost,
                    "r": y - wpre - wpost,
                    "sig": max(
                        float(slow[ji]), float(fast[ji]), float(gvz_val[gk]) / GVZ_HOURLY_DIV
                    ),
                }
            )
    out.sort(key=lambda o: (o["t"], o["ft"]))
    return out


def _rank_q(z: np.ndarray) -> float:
    zs = np.sort(z)
    k = min(len(zs), math.ceil(NOMINAL * (len(zs) + 1)))
    return float(zs[k - 1])


def _beta(hist: list[dict[str, Any]], fix: str) -> float | None:
    same = [o for o in hist if o["fix"] == fix][-BETA_WINDOW:]
    if len(same) < BETA_MIN:
        return None
    x = np.array([o["wpre"] for o in same])
    yy = np.array([o["y"] for o in same])
    den = float(np.dot(x, x))
    return min(max(float(np.dot(x, yy) / den), 0.0), BETA_MAX) if den > 0 else 1.0


def _sr2_series(hist: list[dict[str, Any]]) -> dict[str, tuple[list[float], list[float]]]:
    last: dict[tuple[str, float], dict[str, Any]] = {}
    for o in hist:  # hist is sorted by issue time, so the last write per fix is its last slot
        last[(o["fix"], o["ft"])] = o
    res: dict[str, tuple[list[float], list[float]]] = {}
    lam = 0.5 ** (1.0 / SR_HALF_LIFE)
    for kind in ("AM", "PM"):
        fts = sorted(ft for (k, ft) in last if k == kind)
        s2: list[float] = []
        cur = float("nan")
        for ft in fts:
            r2 = last[(kind, ft)]["r"] ** 2
            cur = r2 if math.isnan(cur) else lam * cur + (1 - lam) * r2
            s2.append(cur)
        res[kind] = (fts, s2)
    return res


def _walk(hist: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """beta, e and s_R^2 of every history origin, walk-forward (what each had at its own issue time)."""
    sr = _sr2_series(hist)
    n = len(hist)
    beta = np.full(n, np.nan)
    e = np.full(n, np.nan)
    sr2 = np.full(n, np.nan)
    for i, o in enumerate(hist):
        resolved = [x for x in hist[:i] if x["ft"] <= o["t"]]
        b = _beta(resolved, o["fix"])
        if b is not None:
            beta[i] = b
            e[i] = o["y"] - b * o["wpre"]
        fts, s2 = sr[o["fix"]]
        m = bisect.bisect_right(fts, o["t"])
        if m >= MIN_SR_FIXES:
            sr2[i] = s2[m - 1]
    return beta, e, sr2


def forecast_open(hist: list[dict[str, Any]], o: dict[str, Any]) -> dict[str, Any] | None:
    """P4, E3c and R4c for the open origin ``o`` (keys t, ft, fix, bucket, hours, pl, wpre, sig) from the
    origins of already-published fixes ``hist`` (sorted by issue time)."""
    resolved = [x for x in hist if x["ft"] <= o["t"]]
    beta = _beta(resolved, o["fix"])
    if beta is None:
        return None
    _beta_h, e_h, sr2_h = _walk(hist)
    fts, s2 = _sr2_series(hist)[o["fix"]]
    m = bisect.bisect_right(fts, o["t"])
    if m < MIN_SR_FIXES:
        return None
    sr2 = s2[m - 1]
    idx = [
        j
        for j, x in enumerate(hist)
        if x["ft"] <= o["t"]
        and x["bucket"] == o["bucket"]
        and np.isfinite(e_h[j])
        and np.isfinite(sr2_h[j])
    ][-CONF_WINDOW:]
    if len(idx) < CONF_MIN:
        return None
    zE = np.array([abs(e_h[j]) / (hist[j]["sig"] * math.sqrt(hist[j]["hours"])) for j in idx])
    zR = np.array(
        [abs(e_h[j]) / math.sqrt(hist[j]["sig"] ** 2 * hist[j]["hours"] + sr2_h[j]) for j in idx]
    )
    qE, qR = _rank_q(zE), _rank_q(zR)
    wE = qE * o["sig"] * math.sqrt(o["hours"])
    wR = qR * math.sqrt(o["sig"] ** 2 * o["hours"] + sr2)
    centre = beta * o["wpre"]
    return {
        "beta": beta,
        "centre_logret": centre,
        "p4_value": o["pl"] * math.exp(centre),
        "half_e3c": wE,
        "half_r4": wR,
        "half_r4c": K_R4C[o["fix"]] * wR,
        "sr2": sr2,
        "q_e3c": qE,
        "q_r4": qR,
        "n_beta": len([x for x in resolved if x["fix"] == o["fix"]][-BETA_WINDOW:]),
        "n_conf": len(idx),
    }


def open_origin(
    events: list,
    known_ts: np.ndarray,
    logp: np.ndarray,
    slow: np.ndarray,
    fast: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,
    key: str,
    d: pd.Timestamp,
    slot: int,
) -> tuple[dict[str, Any] | None, list[KnownInput], str]:
    """The features at issue slot ``slot`` for the still-unpublished target fix (``key``, ``d``), or the reason
    it cannot be made. Uses only inputs known at the slot time (returned as KnownInput for the leak guard)."""
    ft_dt = nextfix._at(
        d, nextfix.IBJA_AM_PUBLISH_UTC if key == "AM" else nextfix.IBJA_PM_PUBLISH_UTC
    )
    ft = ft_dt.timestamp()
    t = _slot_time(d, ISSUES[key][slot])
    hours = (ft - t) / 3600
    b = bucket_of(hours)
    if b is None or hours > MAX_HOURS:
        return None, [], "hours_out_of_range"
    times = [e[0].timestamp() for e in events]
    i = bisect.bisect_right(times, t) - 1
    if i < 0 or times[i] >= ft:
        return None, [], "no_last_fix"
    lt, _, _, pl = events[i]
    ji, jl = _bar(known_ts, t), _bar(known_ts, lt.timestamp())
    if ji is None or jl is None or pl <= 0:
        return None, [], "stale_bars"
    if not (np.isfinite(slow[ji]) and np.isfinite(fast[ji])):
        return None, [], "vol_warmup"
    gk = int(np.searchsorted(gvz_ts, t, side="right")) - 1
    if gk < 0:
        return None, [], "no_gvz"
    wpre = float(logp[ji] - logp[jl])
    inputs = [
        KnownInput("last_fix", "ibja", pd.Timestamp(lt)),
        KnownInput("bar_at_issue", "yahoo_1h", pd.Timestamp(known_ts[ji], unit="s", tz="UTC")),
        KnownInput("bar_at_last_fix", "yahoo_1h", pd.Timestamp(known_ts[jl], unit="s", tz="UTC")),
        KnownInput("gvz", "yahoo_1d", pd.Timestamp(gvz_ts[gk], unit="s", tz="UTC")),
    ]
    o = {
        "t": t,
        "ft": ft,
        "fix": key,
        "slot": slot,
        "bucket": b,
        "hours": hours,
        "pl": pl,
        "wpre": wpre,
        "sig": max(float(slow[ji]), float(fast[ji]), float(gvz_val[gk]) / GVZ_HOURLY_DIV),
        "last_fix_at": lt,
    }
    return o, inputs, ""


# ── the record ───────────────────────────────────────────────────────────────────────────────────


def load_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "rule_sha256": RULE_SHA256,
            "registered_from": RULE["registered_from"],
            "entries": [],
            "skipped": {},
            "gvz": {},
        }
    rec = json.loads(
        path.read_text(encoding="utf-8")
    )  # an unreadable record raises: never overwritten
    if not isinstance(rec, dict) or rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError(f"{path.name} is not an ADR 082 record for hash {RULE_SHA256}")
    return rec


def gvz_known_at(day: str) -> float:
    """^GVZ's close of ``day`` (YYYY-MM-DD) is known from 22:00Z that day (ADR 081's convention)."""
    return datetime.fromisoformat(day + "T22:00:00+00:00").timestamp()


def _entry_id(key: str, d: pd.Timestamp, slot: int) -> str:
    return f"{key}|{d.strftime('%Y-%m-%d')}|{slot}"


def candidate_slots(now: datetime) -> list[tuple[str, pd.Timestamp, int]]:
    """(fix kind, target date, slot) whose issue time is within the lateness window before ``now``."""
    out = []
    for key, specs in ISSUES.items():
        for slot, (off, ih, im) in enumerate(specs):
            for back in range(0, 3):  # the slot's own calendar day, up to 2 days back
                s_day = (now - timedelta(days=back)).date()
                s = datetime(s_day.year, s_day.month, s_day.day, ih, im, tzinfo=UTC)
                if not (timedelta(0) <= now - s <= LATENESS):
                    continue
                d = pd.Timestamp(s_day - timedelta(days=off))
                if d.dayofweek < 5:  # IBJA publishes on weekdays; a holiday voids the entry later
                    out.append((key, d, slot))
    return out


def update(
    rec: dict[str, Any],
    events: list,
    g: pd.Series,
    gvz: dict[str, float],
    now: datetime,
) -> dict[str, Any]:
    """Add this run's entries, resolve published targets, void entries whose fix never came."""
    rec = {**rec, "gvz": gvz, "skipped": dict(rec.get("skipped", {}))}
    entries = list(rec["entries"])
    have = {e["id"] for e in entries}
    idx = pd.DatetimeIndex(g.index)
    known_ts = np.asarray((idx - pd.Timestamp("1970-01-01", tz="UTC")).total_seconds(), dtype=float)
    logp = np.log(g.to_numpy(float))
    slow, fast = hourly_features(known_ts, logp)
    g_dates = sorted(gvz)
    gvz_ts = np.array([gvz_known_at(d) for d in g_dates], float)
    gvz_val = np.array([gvz[d] / 100.0 for d in g_dates], float)
    hist: list[dict[str, Any]] | None = None
    for key, d, slot in candidate_slots(now):
        eid = _entry_id(key, d, slot)
        if eid in have:
            continue
        s_time = datetime.fromtimestamp(_slot_time(d, ISSUES[key][slot]), UTC)
        if s_time < REGISTERED_FROM:
            continue

        def skip(reason: str, eid: str = eid) -> None:
            rec["skipped"][reason] = rec["skipped"].get(reason, 0) + 1
            logger.info("ADR 082 shadow: %s skipped (%s)", eid, reason)

        ft_dt = nextfix._at(
            d, nextfix.IBJA_AM_PUBLISH_UTC if key == "AM" else nextfix.IBJA_PM_PUBLISH_UTC
        )
        if now >= ft_dt:
            skip("logged_after_target")
            continue
        if len(gvz_ts) == 0 or known_ts.size == 0:
            skip("no_inputs")
            continue
        o, inputs, why = open_origin(
            events, known_ts, logp, slow, fast, gvz_ts, gvz_val, key, d, slot
        )
        if o is None:
            skip(why)
            continue
        leaks = find_leaks(pd.Timestamp(s_time) + pd.Timedelta(microseconds=1), inputs)
        if (
            leaks
        ):  # ADR 081's data rule counts an input known exactly at T as known: hence +1 microsecond
            skip("leak_guard")
            continue
        if hist is None:
            hist = resolved_origins(events, known_ts, logp, slow, fast, gvz_ts, gvz_val)
        fc = forecast_open(hist, o)
        if fc is None:
            skip("history_too_short")
            continue
        entries.append(
            {
                "id": eid,
                "kind": key,
                "target_date": d.strftime("%Y-%m-%d"),
                "slot": slot,
                "issued_for": _iso(s_time),
                "logged_at": _iso(now),
                "target_fix_at": _iso(ft_dt),
                "hours_to_fix": round(o["hours"], 4),
                "bucket": o["bucket"],
                "last_fix": round(o["pl"], 2),
                "last_fix_at": _iso(o["last_fix_at"]),
                "w_pre": o["wpre"],
                "sigma_hourly": o["sig"],
                **{k: (round(v, 8) if isinstance(v, float) else v) for k, v in fc.items()},
                "target": None,
                "void": False,
            }
        )
    by_fix = {(e[1].upper(), e[2].strftime("%Y-%m-%d")): e for e in events}
    for e in entries:
        if e["target"] is not None or e["void"]:
            continue
        hit = by_fix.get((e["kind"], e["target_date"]))
        if hit is not None:
            e["target"] = round(hit[3], 2)
            e["target_published_at"] = _iso(hit[0])
        elif now - datetime.fromisoformat(e["target_fix_at"].replace("Z", "+00:00")) > VOID_AFTER:
            e["void"] = True
    rec["entries"] = entries
    return rec


BAND_DAYS_NEEDED = 15  # RULE["promotion"]
P4_LOOKS = (60, 100, 150)  # Interpretation 6 (RULE had one look at 20)


def paired_day_counts(rec: dict[str, Any], p3_folds: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts only (RULE["pairing"]): no price, no error and no hit is read or returned.

    A paired forward day is a target PM fix that is published, has at least one non-void entry and a
    live (not retro) P3 fold with the same target day (``d1``). P4's count (rule v7 at the
    after-close issue) also needs the after-close slot's entry (PM slot 0, 22:15 the day before)."""
    live_targets = {str(f.get("d1")) for f in p3_folds if f.get("d1") and not f.get("retro", False)}
    pm = [
        e
        for e in rec.get("entries", [])
        if e["kind"] == "PM" and not e["void"] and e["target"] is not None
    ]
    band_days = sorted({e["target_date"] for e in pm if e["target_date"] in live_targets})
    p4_days = sorted(
        {e["target_date"] for e in pm if e["slot"] == 0 and e["target_date"] in live_targets}
    )
    by_kind = {
        k: sum(1 for e in rec.get("entries", []) if e["kind"] == k and not e["void"])
        for k in ("AM", "PM")
    }
    return {"band_days": band_days, "p4_days": p4_days, "entries_by_kind": by_kind}


def projected_look_day(have: int, need: int, today: datetime) -> str:
    """The first UTC weekday on which ``need`` would be reached if every later weekday adds one paired
    day (no IBJA holiday and no missed slot): a projection, not a promise."""
    day = today.date()
    while have < need:
        day += timedelta(days=1)
        if day.weekday() < 5:
            have += 1
    return day.isoformat()


def fetch_gvz(cache: dict[str, float]) -> dict[str, float]:  # pragma: no cover - network
    """Daily ^GVZ closes (public data). Falls back to the cache if Yahoo is unreachable."""
    try:
        import yfinance as yf

        df = yf.Ticker("^GVZ").history(period="9mo", interval="1d", auto_adjust=False)
        out = dict(cache)
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        for ts, v in df["Close"].dropna().items():
            day = pd.Timestamp(ts).strftime("%Y-%m-%d")
            if day < today:  # today's bar is still forming: it is never cached as a close
                out[day] = float(v)
        return out
    except Exception as exc:
        logger.warning("ADR 082 shadow: ^GVZ fetch failed (%s); using the cache", exc)
        return cache


def run(now: datetime | None = None, data_dir: Path = DATA_DIR) -> int:
    """Update the record in ``data_dir``. Returns the number of entries. Never touches the live forecast."""
    now = now or datetime.now(UTC)
    if rule_hash() != RULE_SHA256:
        raise RuntimeError(
            "ADR 082 rule no longer hashes to its registered value; nothing is logged"
        )
    ibja_path = data_dir / nextfix.IBJA_PATH.name
    if not ibja_path.exists():
        logger.info("ADR 082 shadow: no IBJA record")
        return 0
    events = nextfix.fix_events(nextfix.load_ibja_full(ibja_path))
    g = nextfix_intraday.load_bars(data_dir)
    path = data_dir / SHADOW_PATH.name
    rec = load_record(path)
    gvz = fetch_gvz(dict(rec.get("gvz", {})))
    rec = update(rec, events, g, gvz, now)
    from ml.demotion import atomic_write_text

    atomic_write_text(path, json.dumps(rec, indent=1) + "\n")
    # Counts only: no prices, no errors, no coverage (ADR 082: nothing is scored before its look).
    logger.info(
        "ADR 082 shadow: %d entries (%d unresolved), skipped %s",
        len(rec["entries"]),
        sum(1 for e in rec["entries"] if e["target"] is None and not e["void"]),
        rec["skipped"],
    )
    c = paired_day_counts(rec, nextfix.load_oos(data_dir / nextfix.P3_OOS_PATH.name))
    nb, np4 = len(c["band_days"]), len(c["p4_days"])
    p4_need = next((n for n in P4_LOOKS if n > np4), P4_LOOKS[-1])
    logger.info(
        "ADR 082 paired forward days: bands %d/%d, P4 %d/%d; entries AM %d, PM %d; "
        "projected look (every later weekday paired): bands %s, P4 %s; band days %s",
        nb,
        BAND_DAYS_NEEDED,
        np4,
        p4_need,
        c["entries_by_kind"]["AM"],
        c["entries_by_kind"]["PM"],
        projected_look_day(nb, BAND_DAYS_NEEDED, now),
        projected_look_day(np4, p4_need, now),
        ",".join(c["band_days"]) or "none",
    )
    return len(rec["entries"])


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run()


if __name__ == "__main__":
    main()
