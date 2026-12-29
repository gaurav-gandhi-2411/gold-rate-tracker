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
from ml import experiment_family_088b as eb
from ml import shadow_088 as sh
from scripts import analysis_silver_088 as an
from scripts import analysis_silver_088b as ab

from tests.reference_088 import Reference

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


def test_nothing_past_a_missing_rate_is_logged_until_it_is_settled(monkeypatch) -> None:
    """A rate read late must not leave entries behind that were made without it."""
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2026, 12, 7, tzinfo=UTC))
    df = bars()
    full = rates(df, am=True)
    late = full.copy()
    late.loc[late["date"] == "2026-12-09", "silver999_pm"] = None  # a Wednesday
    rec = {"entries": []}

    def day(rows: pd.DataFrame, d: int) -> dict:
        now = datetime(2026, 12, d, 13, 40, tzinfo=UTC)
        return sh.update(rec, sh.fixes_from(rows[rows["date"] <= now.date().isoformat()]), df, now)

    for d in (10, 11):
        rec = day(late, d)
        assert max(e["target_at"] for e in rec["entries"]) == "2026-12-09T06:30:00Z"
    filled = day(full, 14)  # it came: every entry is what a record without a gap would have
    expected = {e["slot_utc"]: e for e in sh.build(sh.fixes_from(full), sh.World(df), NOW)}
    assert len(filled["entries"]) == 46  # five days of ten, less Friday's four that aim at today
    for e in filled["entries"]:
        assert {k: v for k, v in e.items() if k != "fetched_at"} == expected[e["slot_utc"]]
    settled = day(late, 14)  # it never came, and three later days did: a holiday
    skipped = [e for e in settled["entries"] if e["slot_utc"] == "2026-12-09T09:00:00Z"]
    assert skipped[0]["target_at"] == "2026-12-10T06:30:00Z"


def test_a_gap_of_a_week_is_not_logged_as_void_while_it_may_be_filled(monkeypatch) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2026, 12, 1, tzinfo=UTC))
    df = bars()
    rows = rates(df, am=True)
    gap = rows[~rows["date"].between("2026-12-02", "2026-12-10")]
    now = datetime(2026, 12, 14, 13, 40, tzinfo=UTC)
    fixes = sh.fixes_from(gap[gap["date"] <= "2026-12-14"])
    assert {f.day.day for f in fixes if f.day >= date(2026, 12, 2)} == {11, 14}
    got = sh.update({"entries": []}, fixes, df, now)["entries"]
    assert got and not any(e["void"] for e in got)
    assert max(e["target_at"] for e in got) < "2026-12-02"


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


@pytest.mark.parametrize("text", ["", "{", '{"entries": [', "[]", "null"])
def test_a_record_that_cannot_be_read_stops_the_run_and_stays_as_it_is(tmp_path, text) -> None:
    """It must never be taken for a first run: that would replace the stored days with an empty record."""
    df = bars()
    rates(df).to_parquet(tmp_path / sh.RATES)
    path = tmp_path / sh.RECORD
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        sh.run(NOW, tmp_path, lambda: df)
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(("rule", "word"), [("rule_hash", "rule"), ("rule_b_hash", "addendum")])
def test_a_changed_rule_stops_the_run(tmp_path, monkeypatch, rule, word) -> None:
    monkeypatch.setattr(sh, rule, lambda: "0" * 64)
    with pytest.raises(RuntimeError, match=word):
        sh.run(NOW, tmp_path, lambda: None)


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


def test_every_number_agrees_with_a_second_calculation() -> None:
    """Against tests/reference_088.py, on rates and bars with holidays, a long gap, a lost morning and stale bars."""
    df = bars()
    df = df[~((df.index >= "2026-11-04T04:00Z") & (df.index < "2026-11-04T12:00Z"))]
    rows = rates(bars(), beta=0.8, noise=0.004, am=True)
    rows = rows[~rows["date"].between("2026-10-05", "2026-10-14") & (rows["date"] != "2026-11-20")]
    rows.loc[rows["date"] == "2026-12-01", "silver999_am"] = None
    ref = Reference(rows, df).entries(NOW)
    got = sh.build(sh.fixes_from(rows), sh.World(df), NOW)
    assert [e["slot_utc"] for e in got] == [sh._iso(s) for s in sorted(ref)]
    seen = {"void": 0, "stale_bars": 0, "no_beta": 0, "no_last_rate": 0, "ranges": 0}
    for e, r in zip(got, (ref[s] for s in sorted(ref)), strict=True):
        if e["void"] or e["skip"]:
            assert r == ({"void": True} if e["void"] else {"skip": e["skip"]})
            seen["void" if e["void"] else e["skip"]] += 1
            continue
        assert e["target_at"] == sh._iso(r["target_at"])
        assert e["beta"] == pytest.approx(r["beta"], rel=1e-9)
        for m in (*sh.BETAS, "hold"):
            assert e[m]["centre"] == pytest.approx(r["centre"][m], rel=1e-9)
            assert e[m]["z"] == pytest.approx(r["z"][m], rel=1e-9)
            assert (e[m]["half"] is None) == (r["half"][m] is None)
            if e[m]["half"] is not None:
                assert e[m]["half"] == pytest.approx(r["half"][m], rel=1e-9)
            assert e["second"][m] == pytest.approx(r["second"][m], rel=1e-9)
        seen["ranges"] += e["one"]["half"] is not None
    assert min(seen.values()) > 0 and seen["ranges"] > 400, seen


def scored(n: int = 20, held: int = 4, **half: float) -> dict:
    """``n`` dates of five issue times; on each date ``held`` of the five errors are small. As it stands the
    fitted version and beta 1.0 beat no change and pass, and beta 0.5 does not."""
    rng = np.random.default_rng(3)
    half = {"fit": 0.010, "one": 0.0135, "half": 0.05, "hold": 0.03, **half}
    out = []
    for i in range(n):
        day, size = (date(2027, 1, 1) + timedelta(days=i)).isoformat(), 1 + 0.2 * rng.random()
        for k in range(5):
            y = (0.015 if k < held - (i % 4 == 0) * (n > 20) else 0.036) * size
            miss = {"fit": 0.3 * y, "one": 0.4 * y, "half": 1.5 * y, "hold": y}
            e = {m: {"centre": y - miss[m], "half": half[m]} for m in miss}
            out.append({"void": False, "skip": None, "target_date": day, "last": 100.0, "target": 100.0 * math.exp(y), **e})  # fmt: skip
    return an.score(out)


def test_each_gate_can_fail_the_look() -> None:
    def failed(res: dict, m: str) -> list[str]:
        return [g for g, ok in res["models"][m]["gates"].items() if not ok]

    ok = scored()
    assert (
        failed(ok, "fit") == failed(ok, "one") == [] and ok["winner"] == "fit"
    )  # the smaller error
    assert "point" in failed(ok, "half")
    assert failed(scored(fit=0.02), "fit") == ["coverage", "wilson"]  # it held every rate
    wide = scored(fit=0.0100, hold=0.0088)
    assert wide["models"]["fit"]["width_ratio"] == pytest.approx(1.136, abs=1e-3)
    assert failed(wide, "fit") == ["width"]
    long = scored(n=300)  # 75% held: inside 72% to 88%, but over 300 dates that is not 80%
    assert long["models"]["fit"]["coverage"] == pytest.approx(0.75)
    assert failed(long, "fit") == ["wilson"]
    assert pytest.approx(0.05 / 3) == an.P_MAX
    assert an._interval_score(-0.03, 0.01) == pytest.approx(0.02 + 0.02 * 2 / 0.2)
    assert an._interval_score(0.01, 0.01) == pytest.approx(0.02)


# -- addendum 1: the second range --------------------------------------------------------------------


def test_the_addendum_is_the_registered_one_and_leaves_the_rule_alone() -> None:
    assert eb.rule_hash() == eb.RULE_B_SHA256
    assert eb.RULE_B["adr088_rule_sha256"] == ef.RULE_SHA256 == ef.rule_hash()
    adr = (ROOT / "docs/adr/088-silver-forecast.md").read_text(encoding="utf-8")
    assert f"SHA-256 of `RULE_B`: `{eb.RULE_B_SHA256}`" in adr
    assert eb.RULE_B["registered_on"] < eb.RULE_B["counts_from"][:10] == ef.REGISTERED_FROM[:10]
    assert pytest.approx(0.05 / 6) == ab.P_MAX
    assert (ab.LOW, ab.HIGH) == (0.72, 0.88)


def test_the_second_range_is_the_formula_and_learns_nothing() -> None:
    got = sh.second_range(0.005, 9.0, 25.0)
    assert got["fit"] == pytest.approx(math.hypot(1.006 * 0.005 * 3, 0.00553))
    assert got["one"] == pytest.approx(math.hypot(1.006 * 0.005 * 3, 0.00852))
    assert got["half"] == pytest.approx(math.hypot(1.006 * 0.005 * 3, 0.01253))
    assert got["hold"] == pytest.approx(1.196 * 0.005 * 5)
    df = bars()
    calm = usable(sh.build(sh.fixes_from(rates(df)), sh.World(df), NOW))
    wild = usable(sh.build(sh.fixes_from(rates(df, noise=0.02)), sh.World(df), NOW))
    assert [e["second"] for e in calm] == [e["second"] for e in wild]
    assert calm[-1]["fit"]["half"] != wild[-1]["fit"]["half"]


def test_a_record_made_without_the_addendum_is_refused(tmp_path) -> None:
    path = tmp_path / sh.RECORD
    path.write_text(json.dumps({"rule_sha256": ef.RULE_SHA256, "entries": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="addendum 1"):
        sh.load_record(path)
    path.unlink()
    assert sh.load_record(path)["rule_b_sha256"] == eb.RULE_B_SHA256


def both(n: int = 20, second: dict[str, float] | None = None, **half: float) -> tuple[dict, dict]:
    """``scored``'s dates with a second range as well; returns what ``decide`` reads."""
    second = {"fit": 0.009, "one": 0.012, "half": 0.05, "hold": 0.03, **(second or {})}
    seen: list = []
    real = an.score
    try:
        an.score = lambda entries, dates=None: seen.append(entries) or real(entries, dates)
        one = scored(n, **half)
    finally:
        an.score = real
    return one, ab.score_second([{**e, "second": second} for e in seen[0]])


def test_one_version_with_one_range_at_most_is_promoted() -> None:
    one, two = both()
    assert one["winner"] == "fit" and two["models"]["fit"]["range_passes"]
    for higher, taken in (
        ("one", "second"),
        ("two", "first"),
    ):  # both pass: the lower score is taken
        table = {"one": one, "two": two}[higher]["models"]["fit"]
        was, table["interval_score_pct"] = table["interval_score_pct"], 9.0
        assert ab.decide(one, two) == {"version": "fit", "range": taken}
        table["interval_score_pct"] = was
    # ADR 088's range is too wide and the second one is not: the case the addendum is for
    one, two = both(fit=0.02, one=0.03)
    assert one["winner"] is None and ab.decide(one, two) == {"version": "fit", "range": "second"}
    # the second range holds everything as well: beta 1.0 is taken, with ADR 088's range
    one, two = both(second={"fit": 0.02, "one": 0.02}, fit=0.02)
    assert ab.decide(one, two) == {"version": "one", "range": "first"}
    one, two = both(second={"fit": 0.02, "one": 0.02}, fit=0.02, one=0.03)
    assert ab.decide(one, two) is None


def test_the_addendum_can_hold_back_adr_088s_range_but_never_let_it_through() -> None:
    one, two = both(second={"fit": 0.02, "one": 0.02, "half": 0.02})
    assert ab.decide(one, two) == {"version": "fit", "range": "first"}
    for m in ("fit", "one"):
        one["models"][m]["p_band"] = 0.01  # passes at 0.05 / 3, not at 0.05 / 6
    assert one["winner"] == "fit" and ab.decide(one, two) is None
    one, two = both()
    for m in sh.BETAS:
        one["models"][m]["gates"]["point"] = one["models"][m]["passes"] = False
    assert ab.decide(one, two) is None  # no range helps a version whose error is not lower
    assert ab.decide(*both(n=19)) is None


def test_each_gate_can_fail_the_second_range() -> None:
    def failed(**kw) -> list[str]:
        got = both(**kw)[1]["models"]["fit"]
        assert got["range_passes"] == (not [g for g, ok in got["gates"].items() if not ok])
        return [g for g, ok in got["gates"].items() if not ok]

    assert failed() == []
    assert failed(second={"fit": 0.02}) == ["coverage", "wilson"]
    assert failed(second={"hold": 0.0080}) == ["width"]  # against the narrower no change of its own
    assert failed(hold=0.0080) == ["width"]  # against ADR 088's no change
    got = both()[1]["models"]["fit"]
    assert set(got["p_band"]) == set(got["width_ratio"]) == {"first", "second"}


def test_the_second_backtest_reads_nothing_from_its_registration_on() -> None:
    df = bars(end=datetime(2027, 1, 8, tzinfo=UTC))
    out = ab.run_shard("world", df)
    assert out["all_dates"]["last"] < "2026-12-29"
    assert out["looks_of_20"]["looks"] >= 1
    # invented prices: world silver follows itself, so its own error is what q_world describes
    assert 0.6 < out["recomputed"]["q_world"] < 1.6
