"""ADR 088: the silver forecast's frozen rule, its walk-forward builder, its record and its scoring. No real rate here."""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import experiment_family_088 as ef
from ml import shadow_088 as sh
from scripts import analysis_silver_088 as an

ROOT = Path(__file__).resolve().parent.parent
START = datetime(2026, 7, 6, tzinfo=UTC)  # a Monday
NOW = datetime(2026, 12, 18, 13, 40, tzinfo=UTC)


def bars(seed: int = 42, start: datetime = START, end: datetime = NOW) -> pd.DataFrame:
    """Invented hourly bars, with the weekend closed."""
    idx = [
        t
        for t in pd.date_range(start, end, freq="h", tz=UTC)
        if not (t.weekday() == 5 or (t.weekday() == 4 and t.hour >= 22) or (t.weekday() == 6 and t.hour < 23))
    ]  # fmt: skip
    rng = np.random.default_rng(seed)
    usd = 30 * np.exp(np.cumsum(rng.normal(0, 0.004, len(idx))))
    return pd.DataFrame({"silver_usd": usd, "usd_inr": 90.0}, index=pd.DatetimeIndex(idx))


def rates(df: pd.DataFrame, beta: float = 1.0, noise: float = 0.001, am: bool = False):
    """Rates that follow the world price with ``beta`` and a little noise, one or two a weekday."""
    world = sh.World(df)
    rng = np.random.default_rng(7)
    rows, d = [], START.date() + timedelta(days=1)
    while d <= NOW.date():
        if d.weekday() < 5:
            row = {"date": d.isoformat(), "silver999_am": None, "silver999_pm": None}
            for kind, col in (("AM", "silver999_am"), ("PM", "silver999_pm")):
                g = world.at(sh._at(d, sh.PUBLISH[kind]))
                if g and (kind == "PM" or am):
                    row[col] = 100.0 * math.exp(beta * g[1] + rng.normal(0, noise))
            rows.append(row)
        d += timedelta(days=1)
    return pd.DataFrame(rows)


def usable(entries):
    return [e for e in entries if not e["void"] and e["skip"] is None]


def test_the_rule_is_the_registered_one_and_the_adr_names_its_hash() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    adr = (ROOT / "docs/adr/088-silver-forecast.md").read_text(encoding="utf-8")
    assert ef.RULE_SHA256 in adr.strip().splitlines()[-1]
    text = " ".join(adr.split())
    slots = ", ".join(f"{h:02d}:{m:02d}" for h, m in sh.SLOTS)
    assert f"Ten issue times each weekday (UTC): {slots}." in text
    look = ef.RULE["look"]
    assert look["min_dates"] == 20 and look["p_max"].startswith("0.05 / 3")
    assert look["band"]["coverage"] == [0.72, 0.88]
    assert ef.RULE["params"]["nominal_publish_utc"] == {"AM": [6, 30], "PM": [11, 30]}


def test_open_hours_leave_out_the_weekend_close() -> None:
    fri, mon = datetime(2026, 12, 18, 13, tzinfo=UTC), datetime(2026, 12, 21, 6, 30, tzinfo=UTC)
    assert sh.open_hours(fri, mon) == pytest.approx(9 + 7.5)
    assert sh.open_hours(fri, fri + timedelta(hours=5)) == pytest.approx(5)
    assert sh.open_hours(fri + timedelta(hours=9), mon) == pytest.approx(7.5)
    assert sh.open_hours(fri, fri + timedelta(days=14)) == pytest.approx(14 * 24 - 2 * 49)


def test_a_bar_is_known_at_its_end_and_goes_stale() -> None:
    w = sh.World(bars())
    t = datetime(2026, 12, 16, 7, 30, tzinfo=UTC)
    assert w.at(t)[0] == datetime(2026, 12, 16, 7, 0, tzinfo=UTC)
    assert w.at(datetime(2026, 12, 12, 1, 0, tzinfo=UTC))[0].day == 11  # Friday's last bar, 3 h old
    assert w.at(datetime(2026, 12, 12, 1, 1, tzinfo=UTC)) is None


def test_nothing_after_the_issue_time_can_change_an_entry() -> None:
    df = bars()
    rows = rates(df, am=True)
    entries = usable(sh.build(sh.fixes_from(rows), sh.World(df), NOW))
    probe = entries[-15]
    s = datetime.fromisoformat(probe["slot_utc"].replace("Z", "+00:00"))
    later = df.copy()
    later.loc[later.index + timedelta(hours=1) > s, "silver_usd"] *= 1.3
    changed = rows.copy()
    after = changed["date"] > probe["target_date"]
    changed.loc[after, ["silver999_am", "silver999_pm"]] *= 0.7
    again = {
        e["slot_utc"]: e for e in usable(sh.build(sh.fixes_from(changed), sh.World(later), NOW))
    }[probe["slot_utc"]]
    assert again == probe
    # ... and the target itself is used for the error only, not for the forecast or the range
    moved = rows.copy()
    moved.loc[
        moved["date"] == probe["target_date"], f"silver999_{probe['target_kind'].lower()}"
    ] *= 1.1
    third = {e["slot_utc"]: e for e in usable(sh.build(sh.fixes_from(moved), sh.World(df), NOW))}[
        probe["slot_utc"]
    ]
    for m in (*sh.BETAS, "hold"):
        assert (third[m]["centre"], third[m]["half"]) == (probe[m]["centre"], probe[m]["half"])
        assert third[m]["z"] != probe[m]["z"]


def test_the_target_is_the_next_rate_and_the_forecast_is_the_formula() -> None:
    df = bars()
    fixes = sh.fixes_from(rates(df, am=True))
    world = sh.World(df)
    entries = {e["slot_utc"]: e for e in usable(sh.build(fixes, world, NOW))}
    morning = entries["2026-12-16T03:30:00Z"]
    assert (morning["target_kind"], morning["target_date"]) == ("AM", "2026-12-16")
    assert morning["last_at"] == "2026-12-15T11:30:00Z"
    noon = entries["2026-12-16T07:30:00Z"]
    assert (noon["target_kind"], noon["last_at"]) == ("PM", "2026-12-16T06:30:00Z")
    friday = entries["2026-12-11T22:15:00Z"]
    assert (friday["target_kind"], friday["target_date"]) == ("AM", "2026-12-14")
    move = (
        world.at(datetime(2026, 12, 16, 7, 30, tzinfo=UTC))[1]
        - world.at(datetime(2026, 12, 16, 6, 30, tzinfo=UTC))[1]
    )
    assert noon["one"]["centre"] == pytest.approx(move)
    assert noon["half"]["centre"] == pytest.approx(move / 2)
    assert noon["fit"]["centre"] == pytest.approx(noon["beta"] * move)
    assert noon["hold"]["centre"] == 0


def test_a_fitted_beta_finds_the_one_that_made_the_rates() -> None:
    df = bars()
    entries = usable(sh.build(sh.fixes_from(rates(df, beta=0.7)), sh.World(df), NOW))
    assert entries[-1]["beta"] == pytest.approx(0.7, abs=0.03)
    assert sh.fit_beta([(NOW, 0.01, -0.02)] * 50, NOW)[0] == 0.0  # clipped, never negative
    assert sh.fit_beta([(NOW, 0.01, 0.01)] * 39, NOW) is None


def test_the_range_needs_20_targets_and_holds_about_80_percent() -> None:
    df = bars()
    entries = usable(sh.build(sh.fixes_from(rates(df)), sh.World(df), NOW))
    first = next(e for e in entries if e["one"]["half"] is not None)
    before = {e["target_at"] for e in entries if e["target_at"] <= first["slot_utc"]}
    assert len(before) == 20
    got = an.score(entries)
    assert 0.65 < got["models"]["one"]["coverage"] < 0.95
    assert got["models"]["one"]["mae_ratio"] < 0.8 and got["models"]["one"]["gates"]["point"]


def test_a_forecast_worse_than_no_change_never_wins() -> None:
    df = bars()
    other = bars(seed=1)  # rates that follow another market: the forecast is noise
    entries = usable(sh.build(sh.fixes_from(rates(other)), sh.World(df), NOW))
    got = an.score(entries, 20)
    assert got["dates"] == 20 and got["winner"] is None
    assert not got["models"]["one"]["gates"]["point"]


def test_fewer_dates_than_registered_name_no_winner() -> None:
    df = bars()
    entries = usable(sh.build(sh.fixes_from(rates(df)), sh.World(df), NOW))
    assert an.score(entries, 19)["winner"] is None


def test_holidays_and_gaps_are_logged_not_filled() -> None:
    df = bars()
    rows = rates(df)
    rows = rows[~rows["date"].between("2026-12-07", "2026-12-15")]
    df = df[~((df.index >= "2026-12-16T00:00Z") & (df.index < "2026-12-16T06:00Z"))]
    got = {e["slot_utc"]: e for e in sh.build(sh.fixes_from(rows), sh.World(df), NOW)}
    assert got["2026-12-07T09:00:00Z"] == {"slot_utc": "2026-12-07T09:00:00Z", "void": True}
    assert got["2026-12-16T05:30:00Z"]["skip"] == "no_last_rate"
    assert not any(e["slot_utc"].startswith("2026-12-18") for e in got.values())  # not over yet


def test_the_record_only_grows_and_starts_at_the_registration(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2026, 12, 14, tzinfo=UTC))
    df = bars()
    rows = rates(df, am=True)
    rows.to_parquet(tmp_path / sh.RATES)
    first = sh.run(NOW - timedelta(days=1), tmp_path, lambda: df)
    one = json.loads((tmp_path / sh.RECORD).read_text(encoding="utf-8"))
    assert min(e["slot_utc"] for e in one["entries"]) == "2026-12-14T01:00:00Z"
    second = sh.run(NOW, tmp_path, lambda: df * 1.01)
    two = json.loads((tmp_path / sh.RECORD).read_text(encoding="utf-8"))
    assert two["entries"][: len(one["entries"])] == one["entries"]
    assert second["dates"] == first["dates"] + 1 and second["needed"] == 20


def test_a_run_without_bars_or_with_another_record_writes_nothing(tmp_path, capsys) -> None:
    df = bars()
    rates(df).to_parquet(tmp_path / sh.RATES)

    def broken() -> pd.DataFrame:
        raise RuntimeError("https://example.test/?token=abc")

    assert sh.run(NOW, tmp_path, broken) is None
    assert "RuntimeError" in capsys.readouterr().out
    assert not (tmp_path / sh.RECORD).exists()
    (tmp_path / sh.RECORD).write_text('{"rule_sha256": "x", "entries": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="not an ADR 088 record"):
        sh.run(NOW, tmp_path, lambda: df)


def test_the_log_holds_counts_only(tmp_path, caplog, capsys) -> None:
    df = bars()
    rates(df).to_parquet(tmp_path / sh.RATES)
    with caplog.at_level("INFO"):
        got = sh.run(NOW, tmp_path, lambda: df)
    assert set(got) == {"entries", "dates", "needed", "skipped", "void"}
    assert (
        caplog.messages == [f"ADR 088 shadow: {json.dumps(got)}"] and capsys.readouterr().out == ""
    )


def test_the_backtest_reads_nothing_from_the_registration_on(monkeypatch) -> None:
    end = sh.REGISTERED_FROM + timedelta(days=10)
    df = bars(end=end)
    seen = {}
    real = sh.World

    class Spy(real):
        def __init__(self, b: pd.DataFrame) -> None:
            seen["last"] = max(b.index)
            super().__init__(b)

    monkeypatch.setattr(sh, "World", Spy)
    out = an.run_shard("world", df)
    assert seen["last"] < pd.Timestamp(sh.REGISTERED_FROM)
    assert date.fromisoformat(out["last_rate"]) < sh.REGISTERED_FROM.date()
    assert out["looks_of_20"]["n"] >= 1
