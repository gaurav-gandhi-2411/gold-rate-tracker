"""scripts/analysis_shop_fallback.py on an invented world with a known answer. No real rate is read."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest
from ml import calibration
from scripts import analysis_shop_fallback as sf

D0 = datetime(2026, 8, 3, tzinfo=UTC)


def world(days: int = 70):
    """IBJA moves 10 a day from 10000; Tanishq is 4% above the day's afternoon rate; Malabar is Tanishq + 7."""
    fixes, readings, malabar, ibja = [], [], [], []
    for i in range(days):
        d, rate = D0 + timedelta(days=i), 10000.0 + 10 * i
        fixes += [(d.replace(hour=6, minute=30), rate), (d.replace(hour=11, minute=30), rate)]
        readings.append((d.replace(hour=12, minute=30), rate * 1.04))
        malabar.append((d.replace(hour=12, minute=15), rate * 1.04 + 7, d.replace(hour=5)))
        ibja.append({"date": d.strftime("%Y-%m-%d"), "pm_916": rate * 10, "am_916": rate * 10})
    return readings, malabar, fixes, pd.DataFrame(ibja)


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fit stamps itself with today's date, which nothing here uses."""

    class Day(date):
        @classmethod
        def today(cls) -> date:
            return date(2026, 12, 30)

    monkeypatch.setattr(calibration, "date", Day)


def test_tracking_finds_the_planted_gap() -> None:
    readings, malabar, _f, _i = world()
    got = sf.tracking(readings, malabar)
    assert (got["days"], got["worst_gap"], got["days_equal_at_last_reading"]) == (70, 7, 0)
    assert got["signed_gap"] == {"mean": 7.0, "ci95": [7.0, 7.0]}
    assert got["share_within_25"] == 1.0 and got["share_equal_within_1_rupee"] == 0.0
    assert set(got["size_by_weekday"]) == {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
    # a rate read on another day is no match, and too few days say nothing but their number
    late = [(t + timedelta(days=1), v, o) for t, v, o in malabar[-1:]]
    assert sf.tracking(readings, late) == {"days": 0, "readings": 0}
    assert sf.tracking(readings[:3], malabar) == {"days": 3, "readings": 3}


def test_stand_in_uses_only_what_was_known_and_gives_each_error() -> None:
    readings, malabar, fixes, ibja = world()
    got = sf.stand_in(readings, malabar, fixes, ibja, [])
    for age, stale_days in ((12, 1), (24, 1), (48, 2), (72, 3)):
        cell = got[f"{age}h"]
        assert cell["malabar"]["mean"] == 7.0 and cell["malabar"]["worst"] == 7
        assert cell["malabar_plus_gap"]["mean"] == 0.0  # the gap between the two never changes here
        assert cell["old_reading"]["mean"] == pytest.approx(10.4 * stale_days, abs=0.06)
        assert cell["ibja_markup"]["mean"] < 0.05  # the markup is constant here
        assert cell["page_estimate"]["mean"] < 1
        assert cell["with_world_price"] == 0
        assert cell["ibja_markup_world"]["mean"] == cell["ibja_markup"]["mean"]
    assert got["24h"]["old_reading"]["malabar_minus_this"]["mean"] == pytest.approx(-3.4, abs=0.06)
    # a reading of the last hours, however wrong, changes nothing: it is not known in the simulated gap
    odd = [(t, v) for t, v in readings] + [(readings[-1][0] - timedelta(hours=5), 1.0)]
    again = sf.stand_in(sorted(odd), malabar, fixes, ibja, [])
    assert again["72h"]["ibja_markup"]["mean"] >= 0
    base = sf.stand_in(readings[:-1], malabar, fixes, ibja, [])["12h"]
    assert again["12h"]["days"] == base["days"] + 1


def test_nothing_after_the_cutoff_is_scored() -> None:
    readings, malabar, fixes, ibja = world(170)
    assert readings[-1][0] > sf.CUTOFF
    before = len([r for r in readings if r[0] < sf.CUTOFF])
    assert sf.stand_in(readings, malabar, fixes, ibja, [])["12h"]["days"] <= before


def test_the_world_move_is_half_passed_through() -> None:
    bars = [(D0, 100.0), (D0 + timedelta(hours=10), 121.0)]
    assert sf.bar_at(bars, D0 + timedelta(hours=3)) == 100.0
    assert sf.bar_at(bars, D0 + timedelta(hours=4)) is None
    assert sf.bar_at(bars, D0 + timedelta(hours=10)) == 121.0
    assert math.isclose((121.0 / 100.0) ** 0.5, 1.1)


def test_availability_counts_runs_days_and_gaps() -> None:
    rows = []
    for h in (0, 6, 12, 18, 48, 54):
        at = (D0 + timedelta(hours=h)).isoformat()
        rows.append({"capture_utc": at, "source": "grt", "observed_at": at})
        if h != 12:
            rows.append(
                {
                    "capture_utc": at,
                    "source": "malabar",
                    "observed_at": (D0 + timedelta(hours=h - 2)).isoformat(),
                }
            )
    got = sf.availability(pd.DataFrame(rows))
    assert (got["stored_runs"], got["stored_runs_with_malabar"]) == (6, 5)
    assert (got["days"], got["days_with_malabar"]) == (3, 2)
    assert (got["gaps_over_13h"], got["longest_gap_h"]) == (1, 30.0)
    assert got["hours_since_malabar_set_it"]["median"] == 2.0


def test_a_mean_over_few_days_is_not_given() -> None:
    assert sf.mean_ci({f"2026-08-{d:02d}": [1.0] for d in range(1, 5)}) is None
