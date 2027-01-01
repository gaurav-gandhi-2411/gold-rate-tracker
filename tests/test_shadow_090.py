"""ADR 090's writer on invented rates: only inputs known before the reading, entries that never change, counts only."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from ml import shadow_090 as sh
from ml.experiment_family_090 import RULE_SHA256

LIVE = "https://www.tanishq.co.in/gold-rate.html?lang=en_IN"
START = datetime(2026, 11, 1, tzinfo=UTC)
NOW = datetime(2027, 1, 12, 18, 0, tzinfo=UTC)


def _z(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def world(shift: float = 0.0, after: datetime | None = None) -> tuple:
    """Invented rates: IBJA 100 a day, the shop 20 above it, Malabar 7 below the shop. From ``after`` on, all + shift."""

    def v(t: datetime) -> float:
        return 100.0 + (t - START).days % 9 + (shift if after and t >= after else 0.0)

    days = [START + timedelta(days=d) for d in range((NOW - START).days + 1)]
    readings = [
        (d + timedelta(hours=h), v(d + timedelta(hours=h)) + 20) for d in days for h in (5, 12)
    ]
    malabar = [
        (d + timedelta(hours=h), v(d + timedelta(hours=h)) + 13)
        for d in days
        for h in (0, 6, 11, 18)
    ]
    ibja = pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in days],
            "pm_916": [10 * v(d + timedelta(hours=11.5)) for d in days],
        }
    )
    fixes = [(d + timedelta(hours=11.5), v(d + timedelta(hours=11.5))) for d in days]
    return ([r for r in readings if r[0] < NOW], malabar, fixes, ibja)


EMPTY = {"schema_version": 1, "rule_sha256": RULE_SHA256, "entries": []}


def test_the_candidate_is_the_old_rate_moved_by_malabars_change() -> None:
    readings, malabar, fixes, ibja = world()
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    f = sh.forecasts(readings, malabar, fixes, ibja, t, timedelta(hours=48))
    old_at = datetime(
        2027, 1, 4, 5, tzinfo=UTC
    )  # the reading exactly 48 h back is known, nothing later is
    old = dict(readings)[old_at]
    assert f["old_at"] == _z(old_at) and f["old"] == old
    now_m = dict(malabar)[datetime(2027, 1, 6, 0, tzinfo=UTC)]
    then_m = dict(malabar)[datetime(2027, 1, 4, 0, tzinfo=UTC)]
    assert f["candidate"] == pytest.approx(old + now_m - then_m)
    # the estimate: IBJA's last rate before t, on the line learned from the shop's evening readings (20 above)
    assert f["estimate"] == pytest.approx(
        dict(fixes)[datetime(2027, 1, 5, 11, 30, tzinfo=UTC)] + 20, abs=0.5
    )


@pytest.mark.parametrize("age", [12, 24, 48, 72])
def test_nothing_at_or_after_the_reading_changes_a_forecast(age: int) -> None:
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    a = sh.forecasts(*world(), t, timedelta(hours=age))
    b = sh.forecasts(*world(shift=50.0, after=t), t, timedelta(hours=age))
    assert "skip" not in a and a == b


@pytest.mark.parametrize("age", [12, 24, 48, 72])
def test_hidden_readings_are_not_used(age: int) -> None:
    readings, malabar, fixes, ibja = world()
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    cut = t - timedelta(hours=age)
    spoiled = [(at, v + 900 if cut < at < t else v) for at, v in readings]
    assert sh.forecasts(spoiled, malabar, fixes, ibja, t, timedelta(hours=age)) == sh.forecasts(
        readings, malabar, fixes, ibja, t, timedelta(hours=age)
    )


def test_the_exact_moments_at_the_edges() -> None:
    readings, malabar, fixes, ibja = world()
    t, day = datetime(2027, 1, 6, 5, tzinfo=UTC), timedelta(hours=24)

    def f(m=malabar, i=ibja, at=t) -> dict:
        return sh.forecasts(readings, m, fixes, i, at, day)

    # a Malabar rate stamped at the reading's own moment is not known before it; one exactly 24 hours old still counts
    assert f(sorted([*malabar, (t, 999.0)])) == f()
    old_ones = [x for x in malabar if x[0] <= t - day - timedelta(hours=5)]
    assert "skip" not in f(sorted([*old_ones, (t - day, 113.0)]))
    late = [*old_ones, (t - day - timedelta(seconds=1), 113.0)]
    assert f(late)["skip"] == "no_malabar_now"
    # the fit takes the rates published before t - a: not one published at that moment, nor one after it
    noon = datetime(2027, 1, 6, 11, 30, tzinfo=UTC)
    base = f(at=noon)
    for d in ("2027-01-05", "2027-01-06"):
        spoiled = ibja.assign(pm_916=ibja["pm_916"].where(ibja["date"] != d, 5000.0))
        assert f(i=spoiled, at=noon)["estimate"] == base["estimate"], d
    known = ibja.assign(pm_916=ibja["pm_916"].where(ibja["date"] != "2027-01-04", 5000.0))
    assert f(i=known, at=noon)["estimate"] != base["estimate"]


def test_a_gap_of_exactly_twelve_hours_is_real_and_a_skipped_one_is_not_counted() -> None:
    readings, malabar, fixes, ibja = world()
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    kept = [r for r in readings if r[0] <= t - timedelta(hours=17) or r[0] >= t]
    for gap, real in (
        (timedelta(hours=12), True),
        (timedelta(hours=12) - timedelta(seconds=1), False),
    ):
        rec = sh.update(EMPTY, sorted([*kept, (t - gap, 120.0)]), malabar, fixes, ibja, NOW)
        assert ("real" in {e["target_at"]: e for e in rec["entries"]}[_z(t)]) is real
    e = {"target_at": _z(t), "ages": {"12": {"skip": "no_old_reading"}}}
    c = sh.count_summary(
        {"entries": [{**e, "real": {"skip": "no_malabar_now"}}, {**e, "real": {"candidate": 1}}]}
    )
    assert (c["episodes"], c["days"]) == (1, 0)  # an episode needs its own two forecasts only


def test_two_rows_with_one_stamp_are_one_target() -> None:
    readings, malabar, fixes, ibja = world()
    twice = sorted([*readings, *[r for r in readings if r[0] >= datetime(2027, 1, 5, tzinfo=UTC)]])
    at = [e["target_at"] for e in sh.update(EMPTY, twice, malabar, fixes, ibja, NOW)["entries"]]
    assert len(at) == len(set(at)) == 18


def test_a_missing_or_old_input_is_a_counted_skip() -> None:
    readings, malabar, fixes, ibja = world()
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    day = timedelta(hours=24)

    def why(r=readings, m=malabar, f=fixes, i=ibja) -> str:
        return str(sh.forecasts(r, m, f, i, t, day).get("skip"))

    assert why() == "None"
    assert why(r=[x for x in readings if x[0] > t - day]) == "no_old_reading"
    assert why(m=[x for x in malabar if x[0] < t - timedelta(hours=25)]) == "no_malabar_now"
    assert why(m=[x for x in malabar if x[0] > t - timedelta(hours=20)]) == "no_malabar_then"
    assert why(f=[]) == "no_estimate" and why(i=ibja.head(20)) == "no_estimate"


def test_targets_start_at_the_registration_and_wait_until_no_input_can_arrive() -> None:
    readings, malabar, fixes, ibja = world()
    rec = sh.update(EMPTY, readings, malabar, fixes, ibja, NOW)
    at = [e["target_at"] for e in rec["entries"]]
    assert at[0] == "2027-01-02T05:00:00Z"
    assert at[-1] == "2027-01-10T12:00:00Z"  # 48 h old; the next one is not
    t = datetime(2027, 1, 6, 5, tzinfo=UTC)
    early = [x for x in malabar if x[0] < t]
    assert not sh.ready(t, early, fixes, t + timedelta(days=2))
    assert not sh.ready(t, malabar, [x for x in fixes if x[0] < t], t + timedelta(days=2))
    assert sh.ready(t, early, fixes, t + timedelta(days=5))
    assert sh.ready(t, malabar, fixes, t + timedelta(days=2))
    assert not sh.ready(t, malabar, fixes, t + timedelta(hours=47))


def test_a_stored_entry_never_changes_and_a_second_run_adds_nothing() -> None:
    first = sh.update(EMPTY, *world(), NOW)
    again = sh.update(first, *world(shift=70.0, after=START), NOW)
    assert again == first


def test_real_stale_episodes_hide_nothing_and_are_counted_apart() -> None:
    readings, malabar, fixes, ibja = world()
    gone = datetime(2027, 1, 5, 12, tzinfo=UTC), datetime(2027, 1, 8, 5, tzinfo=UTC)
    rec = sh.update(
        EMPTY, [r for r in readings if not gone[0] < r[0] < gone[1]], malabar, fixes, ibja, NOW
    )
    by = {e["target_at"]: e for e in rec["entries"]}
    back = by["2027-01-08T05:00:00Z"]
    assert back["real"]["old_at"] == "2027-01-05T12:00:00Z"
    # 05:00 is 17 h after 12:00 the day before (a real gap); 12:00 is 7 h after 05:00 (none)
    assert "real" in by["2027-01-10T05:00:00Z"] and "real" not in by["2027-01-10T12:00:00Z"]
    c = sh.count_summary(rec)
    assert c["episodes"] == sum("real" in e for e in rec["entries"])
    assert c["days"] == len({sh.ist_day(e["target_at"]) for e in rec["entries"]})
    assert (c["needed"], c["episodes_needed"]) == (120, 20) and c["skipped"] == {}


def test_a_target_with_one_age_missing_is_not_a_counted_day() -> None:
    e = {"target_at": "2027-01-06T05:00:00Z", "ages": {"12": {}, "24": {"skip": "no_malabar_then"}}}
    c = sh.count_summary({"entries": [e]})
    assert c["days"] == 0 and c["skipped"] == {"no_malabar_then": 1}


def test_other_sources_and_unusable_rows_are_not_readings() -> None:
    row = {"timestamp": "2027-01-03T05:00:00Z", "22k": 100, "source": LIVE}
    bad = [
        {**row, "source": "backfill"},
        {**row, "22k": None},
        {**row, "22k": True},
        {**row, "22k": -1},
    ]
    assert sh.readings_from([*bad, "x", {**row, "timestamp": "2027-01-03"}, row]) == [
        (datetime(2027, 1, 3, 5, tzinfo=UTC), 100.0)
    ]


def _files(d: Path) -> None:
    readings, malabar, _, ibja = world()
    rows = [{"timestamp": _z(t), "22k": v, "source": LIVE} for t, v in readings]
    (d / "prices.json").write_text(json.dumps(rows), encoding="utf-8")
    ibja.to_parquet(d / "ibja_rates.parquet")
    pd.DataFrame(
        {
            "capture_utc": [_z(t) for t, _ in malabar],
            "source": "malabar",
            "rate_22k": [v for _, v in malabar],
        }
    ).to_parquet(d / "fusion_snapshots.parquet")


def test_a_run_stores_the_record_and_logs_counts_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    _files(tmp_path)
    with caplog.at_level(logging.INFO):
        counts = sh.run(NOW, tmp_path)
    rec = json.loads((tmp_path / sh.RECORD).read_text(encoding="utf-8"))
    assert counts and counts["days"] == 9 and len(rec["entries"]) == counts["targets"] == 18
    assert counts["readings"] == 22
    said = caplog.text + "".join(capsys.readouterr())
    assert "ADR 090 shadow: " + json.dumps(counts) in said
    assert "candidate" not in said and str(rec["entries"][0]["target"]) not in said


def test_it_stops_for_a_foreign_record_a_missing_input_and_a_shop_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sh.run(NOW, tmp_path) is None  # nothing decrypted
    _files(tmp_path)
    path = tmp_path / sh.RECORD
    path.write_text(json.dumps({**EMPTY, "rule_sha256": "x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="not an ADR 090 record"):
        sh.run(NOW, tmp_path)
    path.unlink()
    with monkeypatch.context() as m:
        m.setattr(sh, "rule_hash", lambda: "changed")
        with pytest.raises(RuntimeError, match="no longer hashes"):
            sh.run(NOW, tmp_path)
    monkeypatch.setattr(sh, "is_enabled", lambda shop: shop != "malabar")
    assert sh.run(NOW, tmp_path) is None and not path.exists()
