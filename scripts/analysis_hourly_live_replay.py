"""Real-data replay of the live hourly model (ADR 083) against the ADR 077 look's predictor.

analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE. Runs on CI only (the
shadow log and the IBJA store are encrypted; the key is a repo secret). Read-only: commits nothing.

Why (GG brief 2026-12-17, item 1b): #4694 put ml.hourly_live into the two hold windows. The ADR 077
look scored the beta 0.5 forecast logged in the shadow (data/nextfix_intraday_shadow.json). This replay
takes exactly the rows that look scored (the same selection: eligible entries, logged before the look
day 2026-12-14, one row per base fix) and recomputes each with ml.hourly_live.pass_through, in two ways:

  A. code   the inputs the shadow stored (g at the fix bar and at the latest bar, their end times),
            so any difference is a difference of code. Must be 0.
  B. bars   a fresh fetch of the last ~60 days of 1-hour bars (ml.macro), so any difference comes from
            the bars (revised or missing), not from the code. Origins older than the fetched bars are
            counted as not covered, never guessed.

It also counts origins the live path would hold anyway (fix older than MAX_HOURS_SINCE_FIX), because
the look scored a forecast there and live will not show one. Aggregates only: counts and differences in
rupees per gram; no price is written.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SHARDS = ["all"]
if "--list-shards" in sys.argv:  # analysis.yml's plan job has no third-party packages: answer first
    print(json.dumps(SHARDS))
    raise SystemExit(0)

import pandas as pd  # after the bare-python --list-shards exit, on purpose

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO))
sys.path.insert(0, str(_REPO / "scripts"))

LOOK_DAY = datetime(2026, 12, 14, tzinfo=UTC)  # the ADR 077 look of run 49263228741 (ADR 083)
TOLERANCE = 0.005  # rupees per gram; forecasts are rounded to 0.01, so a real difference is >= 0.01
# The shadow stores g_fix / g_now rounded to 0.01, so check A (recomputed from those stored values) can
# flip the last cent of a correct forecast; a synthetic world showed it on 1 origin in ~100. A code
# difference larger than one cent is a real one.
CODE_TOLERANCE = 0.01 + 1e-6


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(UTC)


def look_rows(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The rows the ADR 077 look scored, per window (its own selection functions)."""
    import check_adr066_promotion as cp
    from ml import hourly_beta05 as hb

    first_after = _parse(hb.REGISTERED_FROM)
    seen = cp._before(hb.eligible(entries), LOOK_DAY)
    return {w: cp.forward_rows(seen, w, first_after) for w in cp.WINDOWS}


def stored_bars(e: dict[str, Any]) -> pd.Series:
    """The two bar values the shadow stored for this decision, indexed by bar end."""
    idx = pd.DatetimeIndex([_parse(e["g_fix_bar_end"]), _parse(e["g_now_bar_end"])])
    return pd.Series([float(e["g_fix"]), float(e["g_now"])], index=idx).sort_index()


def _g_at(g: pd.Series, bar_end: str) -> float:
    """The fetched value at exactly this bar end (NaN when that bar is not in the fetch)."""
    ts = pd.Timestamp(_parse(bar_end))
    return float(g.get(ts, float("nan")))


def compare(
    rows: list[dict[str, Any]], events: list, g_fresh: pd.Series | None, window: str
) -> dict[str, Any]:
    from ml import hourly_beta05 as hb
    from ml import hourly_live as hl

    out: dict[str, Any] = {"n_rows": len(rows)}
    code_d: list[float] = []
    code_none = 0
    bars_d: list[float] = []
    bars_none = 0
    not_covered = 0
    stale = 0
    why: dict[str, Any] = {
        "n": 0,
        "bar_time_moved": 0,
        "bar_value_revised": 0,
        "same_bars_different_forecast": 0,
        "max_rel_bar_change": 0.0,
    }
    first_bar = g_fresh.index.min() if g_fresh is not None and not g_fresh.empty else None
    for e in rows:
        t = _parse(e["logged_at"])
        look = float(e["pred"][hb.PRED_KEY])
        if float(e.get("hours_since_fix", 0.0)) > hl.MAX_HOURS_SINCE_FIX:
            stale += 1
        a = hl.pass_through(events, stored_bars(e), t, window, e["base"], e["base_date"])
        if a is None:
            code_none += 1
        else:
            code_d.append(abs(a["pred"] - look))
        if first_bar is None or _parse(e["g_fix_bar_end"]) < first_bar.to_pydatetime():
            not_covered += 1
            continue
        b = hl.pass_through(events, g_fresh, t, window, e["base"], e["base_date"])
        if b is None:
            bars_none += 1
        else:
            bars_d.append(abs(b["pred"] - look))
            if abs(b["pred"] - look) > TOLERANCE:
                why["n"] += 1
                why["bar_time_moved"] += (
                    b["g_fix_bar_end"] != e["g_fix_bar_end"]
                    or b["g_now_bar_end"] != e["g_now_bar_end"]
                )
                same_times = (
                    b["g_fix_bar_end"] == e["g_fix_bar_end"]
                    and b["g_now_bar_end"] == e["g_now_bar_end"]
                )
                if same_times:
                    rel = max(
                        abs(_g_at(g_fresh, e["g_fix_bar_end"]) / float(e["g_fix"]) - 1),
                        abs(_g_at(g_fresh, e["g_now_bar_end"]) / float(e["g_now"]) - 1),
                    )
                    why["bar_value_revised"] += rel > 1e-6
                    why["max_rel_bar_change"] = max(why["max_rel_bar_change"], rel)
                    # same times and same values yet a different forecast would be a code difference
                    why["same_bars_different_forecast"] += rel <= 1e-6
    out["code"] = {
        "n_compared": len(code_d),
        "n_no_forecast": code_none,
        "max_abs_diff": max(code_d) if code_d else None,
        "n_exact": sum(d <= TOLERANCE for d in code_d),
        "n_mismatch": sum(d > CODE_TOLERANCE for d in code_d),
    }
    out["bars"] = {
        "n_compared": len(bars_d),
        "n_not_covered_by_fetched_bars": not_covered,
        "n_no_forecast": bars_none,
        "max_abs_diff": max(bars_d) if bars_d else None,
        "median_abs_diff": float(pd.Series(bars_d).median()) if bars_d else None,
        "n_mismatch": sum(d > TOLERANCE for d in bars_d),
        "mismatch_causes": why,
    }
    out["n_live_would_hold_stale_fix"] = stale
    return out


def shard_main() -> dict[str, Any]:  # pragma: no cover - CI only (encrypted data, network)
    from ml import macro, nextfix, nextfix_intraday

    shadow = json.loads((_REPO / "data" / nextfix_intraday.SHADOW_PATH.name).read_text("utf-8"))
    import check_adr066_promotion as cp

    entries = cp.clean_entries(shadow.get("entries"))
    full = nextfix.load_ibja_full(_REPO / "data" / "ibja_rates.parquet")
    events = nextfix.fix_events(full)
    try:
        macro.update_intraday_cache()
        g_fresh = nextfix_intraday.load_bars(_REPO / "data")
        bars_error = None
    except Exception as exc:
        g_fresh, bars_error = None, f"{type(exc).__name__}: {exc}"[:200]
    rows = look_rows(entries)
    return {
        "look_day": LOOK_DAY.strftime("%Y-%m-%d"),
        "tolerance": TOLERANCE,
        "shadow_entries": len(entries),
        "bars_error": bars_error,
        "fetched_bars": 0 if g_fresh is None else len(g_fresh),
        "windows": {w: compare(r, events, g_fresh, w) for w, r in rows.items()},
    }


def main() -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard")
    ap.add_argument("--aggregate", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.shard:
        args.out.mkdir(parents=True, exist_ok=True)
        res = shard_main()
        (args.out / f"{args.shard}.json").write_text(json.dumps(res, indent=2), "utf-8")
        print(json.dumps(res, indent=2))
        return 0
    got = {p.stem: json.loads(p.read_text("utf-8")) for p in sorted(args.aggregate.glob("*.json"))}
    args.out.write_text(json.dumps(got, indent=2), "utf-8")
    print(json.dumps(got, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
