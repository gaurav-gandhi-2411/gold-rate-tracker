"""scripts/analysis_hourly_live_replay.py: the live model (ADR 083) recomputed on the look's origins.

The CI run reads encrypted data, so here the comparison is checked on a synthetic world: a genuine
shadow entry gives zero difference both from its stored inputs and from the bars; an altered entry is
counted as a mismatch; origins older than the fetched bars are counted as not covered, never guessed."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
from ml import nextfix
from ml import nextfix_intraday as nfi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import analysis_hourly_live_replay as rp

from tests.test_hourly_live import _bars, _ibja_following

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "analysis_hourly_live_replay.py"


def _world(tmp_path: Path):
    bars = _bars("2026-08-01", 24 * 33)
    bars.to_parquet(tmp_path / "macro_intraday.parquet")
    _ibja_following(bars, pd.bdate_range("2026-08-03", periods=30)).to_parquet(
        tmp_path / "ibja_rates.parquet"
    )
    events = nextfix.fix_events(nextfix.load_ibja_full(tmp_path / "ibja_rates.parquet"))
    return events, nfi.load_bars(tmp_path)


def _entries(events, g, window: str) -> list[dict]:
    out = []
    t = datetime(2026, 8, 4, 0, 30, tzinfo=UTC)
    while t < datetime(2026, 9, 1, tzinfo=UTC):
        fc = nfi.forecast_at(events, g, t)
        if fc is not None and fc["window"] == window and fc["hours_since_fix"] <= 12:
            out.append({**fc, "logged_at": nfi._iso(t)})
        t += timedelta(hours=1)
    return out


def test_genuine_entries_match_from_stored_inputs_and_from_bars(tmp_path: Path) -> None:
    events, g = _world(tmp_path)
    rows = _entries(events, g, "after_morning_rate")
    assert len(rows) > 20
    res = rp.compare(rows, events, g, "after_morning_rate")
    assert res["code"]["n_compared"] == len(rows) and res["code"]["n_mismatch"] == 0
    # stored g values are rounded to 0.01, so the stored-input check may flip the last cent
    assert res["code"]["max_abs_diff"] <= 0.0100001
    assert res["code"]["n_exact"] >= len(rows) - 3
    assert res["bars"]["n_compared"] == len(rows) and res["bars"]["n_mismatch"] == 0
    assert res["bars"]["max_abs_diff"] == 0.0
    assert res["n_live_would_hold_stale_fix"] == 0


def test_an_altered_forecast_is_counted_as_a_mismatch(tmp_path: Path) -> None:
    events, g = _world(tmp_path)
    rows = _entries(events, g, "after_afternoon_rate")[:5]
    rows[0] = {**rows[0], "pred": {**rows[0]["pred"], "beta_0.5": rows[0]["pred"]["beta_0.5"] + 1}}
    res = rp.compare(rows, events, g, "after_afternoon_rate")
    assert res["code"]["n_mismatch"] == 1 and res["bars"]["n_mismatch"] == 1
    assert abs(res["code"]["max_abs_diff"] - 1.0) < 0.011


def test_origins_without_fetched_bars_are_not_covered_not_guessed(tmp_path: Path) -> None:
    events, g = _world(tmp_path)
    rows = _entries(events, g, "after_morning_rate")[:4]
    res = rp.compare(rows, events, None, "after_morning_rate")
    assert res["bars"]["n_not_covered_by_fetched_bars"] == 4 and res["bars"]["n_compared"] == 0
    assert res["code"]["n_compared"] == 4  # the code check needs no fetch
    late = g[g.index > g.index[-1] - pd.Timedelta(days=3)]
    res2 = rp.compare(rows, events, late, "after_morning_rate")
    assert res2["bars"]["n_not_covered_by_fetched_bars"] == 4


def test_a_revised_bar_is_attributed_to_the_data_not_the_code(tmp_path: Path) -> None:
    events, g = _world(tmp_path)
    rows = _entries(events, g, "after_morning_rate")[:3]
    revised = g.copy()
    ts = pd.Timestamp(rp._parse(rows[0]["g_now_bar_end"]))
    revised[ts] = revised[ts] * 1.002  # the feed revised that bar after the decision was logged
    res = rp.compare(rows, events, revised, "after_morning_rate")
    why = res["bars"]["mismatch_causes"]
    assert res["code"]["n_mismatch"] == 0
    assert why["n"] >= 1 and why["bar_value_revised"] == why["n"]
    assert why["same_bars_different_forecast"] == 0 and why["bar_time_moved"] == 0
    assert abs(why["max_rel_bar_change"] - 0.002) < 1e-6
    # an untouched feed has no mismatch to explain
    assert rp.compare(rows, events, g, "after_morning_rate")["bars"]["mismatch_causes"]["n"] == 0


def test_lists_one_shard_for_analysis_yml() -> None:
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--list-shards"], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == '["all"]'
