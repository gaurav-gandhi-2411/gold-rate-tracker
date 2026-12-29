"""ml/silver_live.py: off means nothing happens; on, the page gets the forecast that was tested. No real rate here."""

from __future__ import annotations

import json
import math
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from ml import shadow_088 as sh
from ml import silver_live as sl
from scripts import apply_adr088_look as ap
from scripts import gg_digest

from tests.test_shadow_088 import bars, rates, usable

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 17, 8, 10, tzinfo=UTC)  # Thursday, after the morning rate


FIT = ("fit", "first")


def look(second: dict | None = None, **fit) -> dict:
    """A look in which only the fitted version passes, with ADR 088's own range unless ``second`` mends the other."""
    row = {
        "mae_pct": 1.0, "coverage": 0.8, "wilson": [0.58, 0.92], "width_pct": 4.0, "interval_score_pct": 5.0,
        "p_point": 0.001, "p_band": 0.001,
    }  # fmt: skip
    wide = {
        "coverage": 0.95, "wilson": [0.76, 0.99], "width_pct": 3.0, "interval_score_pct": 4.0,
        "p_band": {"first": 0.001, "second": 0.001},
    }  # fmt: skip
    return {
        "rule_sha256": sh.RULE_SHA256, "dates": 20, "winner": "fit",
        "models": {
            "fit": {**row, **fit}, "one": {**row, "p_point": 0.2}, "half": {**row, "coverage": 0.95},
            "hold": {"mae_pct": 1.8, "coverage": 0.85, "width_pct": 7.0, "interval_score_pct": 9.0},
        },
        "second": {
            "rule_b_sha256": sh.RULE_B_SHA256, "dates": 20,
            "hold": {k: {"width_pct": w, "interval_score_pct": 9.0} for k, w in (("first", 7.0), ("second", 6.0))},
            "models": {"fit": {**wide, **(second or {})}, "one": wide, "half": wide},
        },
        "promoted": {"version": "fit", "range": "second" if second else "first"},
    }  # fmt: skip


SECOND = {"coverage": 0.75}  # inside its limits: both ranges pass, and this one scores better


@pytest.fixture(scope="module")
def world():
    df = bars()
    return df, rates(df, am=True)


@pytest.fixture
def root(tmp_path, world) -> Path:
    (tmp_path / "data").mkdir()
    (tmp_path / "reports/adr088").mkdir(parents=True)
    (tmp_path / sl.LOOK).write_text(json.dumps(look()))
    put_rates(tmp_path, world[1], NOW)
    return tmp_path


def put_rates(root: Path, df, now: datetime) -> None:
    """The store as it is at ``now``: nothing published later is in it."""
    df = df.copy()
    for kind, col in (("AM", "silver999_am"), ("PM", "silver999_pm")):
        late = [
            sh._at(datetime.fromisoformat(d).date(), sh.PUBLISH[kind]) > now for d in df["date"]
        ]
        df.loc[late, col] = None
    df[df["silver999_pm"].notna() | df["silver999_am"].notna()].to_parquet(root / "data" / sh.RATES)


def page(root: Path) -> dict:
    return json.loads((root / "data" / sl.FORECAST).read_text())


def live(root: Path) -> dict:
    return json.loads((root / "data" / sl.LIVE).read_text())


def test_it_is_off_unless_a_committed_look_passed() -> None:
    flag = re.search(
        r"^  silver_forecast: (true|false),", (ROOT / "flags.js").read_text("utf-8"), re.M
    )
    result = ROOT / sl.LOOK
    won = ap.outcome(json.loads(result.read_text("utf-8"))) if result.exists() else None
    assert won == sl.PROMOTED
    assert flag and (flag[1] == "true") == (won is not None)


def test_off_reads_and_writes_nothing(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(sl, "PROMOTED", None)
    assert sl.run(NOW, tmp_path, lambda: pytest.fail("fetched")) == "off"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("band", ["first", "second"])
@pytest.mark.parametrize("model", ["fit", "one", "half"])
def test_the_forecast_shown_is_the_one_the_shadow_would_log(world, model, band) -> None:
    """At every issue time of four days, against the entry the shadow computes days later."""
    df, table = world
    fixes = sh.fixes_from(table)
    logged = {
        e["slot_utc"]: e for e in usable(sh.build(fixes, sh.World(df), NOW + timedelta(days=1)))
    }
    same = 0
    for back in range(1, 5):
        for hm in sh.SLOTS:
            now = sh._at((NOW - timedelta(days=back)).date(), hm) + timedelta(minutes=20)
            if now.weekday() >= 5:
                continue
            f = sl.forecast(
                [x for x in fixes if x.at <= now], df[df.index <= now], now, (model, band)
            )
            e = logged[f["issued_at"]]
            assert (f["target_at"], f["last"]) == (e["target_at"], e["last"])
            assert f["centre"] == pytest.approx(e[model]["centre"], abs=1e-12)
            half = e[model]["half"] if band == "first" else e["second"][model]
            assert f["half"] == pytest.approx(half, abs=1e-12)
            assert f["hold_half"] == pytest.approx(e["hold"]["half"], abs=1e-12)
            same += 1
    assert same == 30


def test_what_the_page_gets(root, world) -> None:
    assert sl.run(NOW, root, lambda: world[0], FIT) == "forecast issued for 2026-12-17 pm"
    d = page(root)
    f = d["forecast"]
    assert f["issued_at"] == "2026-12-17T07:30:00Z"
    am = float(world[1].set_index("date").loc["2026-12-17", "silver999_am"])
    assert f["base"] == {"date": "2026-12-17", "fix": "am", "per_kg": round(am)}
    assert (f["target"], f["until"]) == (
        {"date": "2026-12-17", "fix": "pm"},
        "2026-12-17T17:30:00Z",
    )
    assert d["record"] == {"days": 20, "miss_pct": 1.0, "no_change_miss_pct": 1.8, "held_pct": 80}
    e = live(root)["days"]["2026-12-17"]
    assert e["move"] is None
    for k, off in (("low", -e["half"]), ("per_kg", 0), ("high", e["half"])):
        assert f[k] == round(am * math.exp(e["centre"] + off))


def test_the_second_range_is_shown_with_its_own_measured_share(root, world) -> None:
    (root / sl.LOOK).write_text(json.dumps(look(SECOND)))
    first = sl.forecast(sh.fixes_from(world[1]), world[0], NOW, FIT)
    sl.run(NOW, root, lambda: world[0], ("fit", "second"))
    e = live(root)["days"]["2026-12-17"]
    assert e["half"] != pytest.approx(first["half"]) and e["centre"] == pytest.approx(
        first["centre"]
    )
    assert e["hold_half"] == pytest.approx(first["hold_half"])  # demotion is ADR 088's, unchanged
    assert page(root)["record"]["held_pct"] == 75
    assert live(root)["range"] == "second"
    with pytest.raises(ValueError, match="did not win"):
        sl.run(NOW, root, lambda: world[0], FIT)
    assert not (root / "data" / sl.FORECAST).exists()


def test_the_days_outcome_is_noted_once_and_the_shown_forecast_is_then_fixed(root, world) -> None:
    df, table = world
    sl.run(NOW, root, lambda: df, FIT)
    later = NOW.replace(hour=11, minute=5)
    sl.run(later, root, lambda: df, FIT)
    shown = live(root)["days"]["2026-12-17"]
    assert shown["issued_at"] == "2026-12-17T10:30:00Z"  # the last one before the rate counts
    after = NOW.replace(hour=13, minute=5)
    put_rates(root, table, after)
    assert sl.run(after, root, lambda: df, FIT) == "forecast issued for 2026-12-18 am"
    got = live(root)["days"]["2026-12-17"]
    day = table.set_index("date").loc["2026-12-17"]
    move = math.log(float(day["silver999_pm"]) / float(day["silver999_am"]))
    assert got == {**shown, "move": pytest.approx(move)}
    # public, and out of the takedown's reach: no rate in it, whatever its size
    numbers = [
        abs(v) for e in live(root)["days"].values() for v in e.values() if isinstance(v, float)
    ]
    assert numbers and max(numbers) < 1 and min(table["silver999_pm"]) > 1
    assert set(got) == {"issued_at", "base", "centre", "half", "hold_half", "move"}
    assert set(got["base"]) == {"date", "fix"}


def test_a_rate_that_is_due_is_waited_for(root, world) -> None:
    put_rates(root, world[1], NOW.replace(hour=6, minute=0))  # the morning rate is not in yet
    assert sl.run(NOW, root, lambda: world[0], FIT) == "no new forecast"
    assert not (root / "data" / sl.FORECAST).exists()
    # on a holiday it never comes: the next evening's forecast is made from the last rate there is
    late = NOW.replace(hour=19, minute=10)
    assert sl.run(late, root, lambda: world[0], FIT) == "forecast issued for 2026-12-18 am"
    base = page(root)["forecast"]["base"]
    assert (base["date"], base["fix"]) == ("2026-12-16", "pm")


def test_without_bars_what_is_shown_stays(root, world) -> None:
    sl.run(NOW, root, lambda: world[0], FIT)
    before = page(root)

    def broken():
        raise OSError("secret address")

    assert sl.run(NOW + timedelta(hours=2), root, broken, FIT) == "no new forecast"
    assert page(root) == before


def test_a_run_long_after_the_issue_time_uses_nothing_published_since(world) -> None:
    df, table = world
    fixes = sh.fixes_from(table)
    now = datetime(2026, 12, 16, 12, 20, tzinfo=UTC)  # the afternoon rate came at 11:30
    f = sl.forecast([x for x in fixes if x.at <= now], df[df.index <= now], now, FIT)
    assert (f["issued_at"], f["base"]["fix"]) == ("2026-12-16T10:30:00Z", "am")


def test_the_known_holidays_are_not_forecast(world) -> None:
    """The eve of 25 December: the shadow, which knows the record, aims at Monday, and so does the page."""
    from tests.test_shadow_088 import NOW as END

    df = bars(end=END + timedelta(days=14))
    s = datetime(2026, 12, 24, 13, 0, tzinfo=UTC)
    fixes = sh.fixes_from(world[1])
    after = [p for p in sl._publications(s) if p[0] > s]
    assert after[0] == (datetime(2026, 12, 28, 6, 30, tzinfo=UTC), "AM")
    last = sh.Fix(sh._at(s.date(), sh.PUBLISH["PM"]), "PM", s.date(), fixes[-1].rate)
    early = [f for f in fixes if f.day < s.date()]
    f = sl.forecast([*early, last], df, s + timedelta(minutes=20), ("one", "first"))
    assert f["target"] == {"date": "2026-12-28", "fix": "am"}


@pytest.mark.parametrize("model", [("one", "first"), ("half", "first"), ("fit", "second")])
def test_only_the_looks_winner_runs(root, world, model) -> None:
    with pytest.raises(ValueError, match="did not win"):
        sl.run(NOW, root, lambda: world[0], model)
    assert not list((root / "data").glob("silver_forecast*"))


@pytest.mark.parametrize(
    "bad", ["loser", "no look", "other live record", "other range", "damaged live record"]
)
def test_anything_wrong_takes_the_forecast_off_the_page(root, world, bad) -> None:
    sl.run(NOW, root, lambda: world[0], FIT)
    model = FIT
    if bad == "loser":
        model = ("one", "first")
    elif bad == "no look":
        (root / sl.LOOK).unlink()
    elif bad == "other live record":
        (root / "data" / sl.LIVE).write_text(json.dumps({**live(root), "model": "half"}))
    elif bad == "other range":
        (root / "data" / sl.LIVE).write_text(json.dumps({**live(root), "range": "second"}))
    else:
        (root / "data" / sl.LIVE).write_text("{")
    with pytest.raises((ValueError, OSError)):
        sl.run(NOW, root, lambda: world[0], model)
    assert not (root / "data" / sl.FORECAST).exists()


def days(
    n: int, miss: float, move: float, half: float = 0.02, hold: float = 0.03, hit_every: int = 1
):
    """``n`` days on which the rate moves by ``move``, the forecast misses by ``miss`` and every ``hit_every``-th
    range is wide enough."""
    return {
        f"2027-02-{i + 1:02d}": {
            "base": {"date": "2027-02-01", "fix": "am"}, "move": move, "centre": move - miss,
            "half": half if i % hit_every == 0 else miss / 2, "hold_half": hold,
        }
        for i in range(n)
    }  # fmt: skip


def test_the_registered_demotion_rules() -> None:
    assert sl.demotion({}) is None
    assert sl.demotion(days(28, 0.01, 0.015)) is None
    # its error: from 20 days on, not before; equal to no change is not good enough
    assert sl.demotion(days(19, 0.016, 0.015)) is None
    assert sl.demotion(days(20, 0.016, 0.015)) == "error"
    assert sl.demotion(days(20, 0.015, 0.015)) == "error"
    # its range: from 10 days on, not before; too narrow, or wider than 1.25 x that of no change
    assert sl.demotion(days(9, 0.01, 0.015, hit_every=9)) is None
    assert sl.demotion(days(10, 0.01, 0.015, hit_every=10)) == "range"
    assert sl.demotion(days(10, 0.01, 0.015, half=0.04)) == "range"
    # a day whose rate never came does not count
    waiting = days(20, 0.016, 0.015)
    waiting["2027-02-20"]["move"] = None
    assert sl.demotion(waiting) is None


def test_a_demotion_is_final_and_reaches_the_summary_once(root, world, monkeypatch) -> None:
    sl.run(NOW, root, lambda: world[0], FIT)
    d = live(root)
    d["days"] = days(20, 0.016, 0.015)
    (root / "data" / sl.LIVE).write_text(json.dumps(d))
    assert sl.run(NOW, root, lambda: pytest.fail("fetched"), FIT) == "demoted (error)"
    assert page(root)["forecast"] is None
    line = gg_digest.silver_forecast_lines(root, NOW + timedelta(hours=10))
    assert len(line) == 1 and "taken off the page" in line[0]
    d = live(root)
    d["days"] = {}
    (root / "data" / sl.LIVE).write_text(json.dumps(d))
    later = NOW + timedelta(days=3)
    assert sl.run(later, root, lambda: pytest.fail("fetched"), FIT) == "demoted (error)"
    assert live(root)["demoted"]["on"] == "2026-12-17T08:10:00Z"
    assert gg_digest.silver_forecast_lines(root, later) == []


def test_the_summary_says_when_an_error_keeps_the_forecast_off(tmp_path) -> None:
    (tmp_path / "data").mkdir()
    flags = (
        (ROOT / "flags.js")
        .read_text("utf-8")
        .replace("silver_forecast: true", "silver_forecast: false")
    )
    (tmp_path / "flags.js").write_text(flags, "utf-8")
    assert gg_digest.silver_forecast_lines(tmp_path, NOW) == []
    (tmp_path / "flags.js").write_text(
        flags.replace("silver_forecast: false", "silver_forecast: true"), "utf-8"
    )
    (line,) = gg_digest.silver_forecast_lines(tmp_path, NOW)
    assert "missing from the page" in line
    (tmp_path / "data" / sl.FORECAST).write_text("{}")
    assert gg_digest.silver_forecast_lines(tmp_path, NOW) == []


def test_the_summary_says_nothing_without_a_forecast_and_survives_a_damaged_file(tmp_path) -> None:
    (tmp_path / "data").mkdir()
    assert gg_digest.silver_forecast_lines(tmp_path, NOW) == []
    for text in ("{", "[]", '{"demoted": {"on": "x", "why": "range"}}', '{"demoted": {"on": "2026-12-17T08:00:00Z", "why": "?"}}'):  # fmt: skip
        (tmp_path / "data" / sl.LIVE).write_text(text)
        assert gg_digest.silver_forecast_lines(tmp_path, NOW) == []


# -- carrying out the look --


def copy_repo(tmp_path: Path) -> Path:
    for rel in ("ml/silver_live.py", "flags.js"):
        (tmp_path / rel).parent.mkdir(exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    text = (tmp_path / "ml/silver_live.py").read_bytes()
    (tmp_path / "ml/silver_live.py").write_bytes(re.sub(rb'(?m)^PROMOTED: tuple\[str, str\] \| None = \(.*?\)', b"PROMOTED: tuple[str, str] | None = None", text))  # fmt: skip
    flags = (tmp_path / "flags.js").read_bytes()
    (tmp_path / "flags.js").write_bytes(flags.replace(b"silver_forecast: true", b"silver_forecast: false"))  # fmt: skip
    return tmp_path


@pytest.mark.parametrize("band", ["first", "second"])
def test_a_passed_look_switches_on_the_winner_and_the_flag(tmp_path, band) -> None:
    r = copy_repo(tmp_path)
    assert ap.apply(look(SECOND if band == "second" else None), r) == ("fit", band)
    on = f'\nPROMOTED: tuple[str, str] | None = ("fit", "{band}")\n'
    assert on in (r / "ml/silver_live.py").read_text("utf-8")
    assert "\n  silver_forecast: true," in (r / "flags.js").read_text("utf-8")
    assert json.loads((r / sl.LOOK).read_text())["winner"] == "fit"
    with pytest.raises(ValueError, match="on already"):
        ap.apply(look(), r)


def test_a_failed_look_changes_only_the_result_file(tmp_path) -> None:
    r = copy_repo(tmp_path)
    before = {p: p.read_bytes() for p in (r / "ml/silver_live.py", r / "flags.js")}
    assert ap.apply({**look(p_band=0.03), "winner": None, "promoted": None}, r) is None
    assert {p: p.read_bytes() for p in before} == before
    assert (r / sl.LOOK).exists()


@pytest.mark.parametrize(
    "bad",
    [
        {"winner": None}, {"winner": "one"}, {"rule_sha256": "0"}, {"dates": 19}, {"dates": 21},
        look(p_point=0.0168) | {"winner": "fit"}, look(p_band=0.0168) | {"winner": "fit"},
        look(coverage=0.7) | {"winner": "fit"}, look(width_pct=7.8) | {"winner": "fit"},
        look(p_point=float("nan")) | {"winner": "fit"},
        {"promoted": None}, {"promoted": {"version": "fit", "range": "second"}},
        {"second": {**look()["second"], "rule_b_sha256": "0"}}, {"second": {**look()["second"], "dates": 19}},
        {"second": {**look()["second"], "hold": {"second": {"width_pct": 6.0, "interval_score_pct": 9.0}}}},
        look(p_band=0.0084),  # enough for ADR 088, not for the addendum
        look({**SECOND, "p_band": {"first": 0.001, "second": 0.0084}}),
        look({**SECOND, "width_pct": 6.7}), look({**SECOND, "interval_score_pct": 9.1}), look({"coverage": 0.7}),
        look({**SECOND, "p_band": {"first": float("nan"), "second": 0.001}}),
    ],
)  # fmt: skip
def test_a_result_that_does_not_follow_the_rule_is_refused(tmp_path, bad) -> None:
    r = copy_repo(tmp_path)
    with pytest.raises(ValueError):
        ap.apply({**look(), **bad}, r)
    assert not (r / "reports").exists()


def test_of_several_passing_versions_the_smallest_error_wins() -> None:
    res = look()
    res["models"]["one"] = {**res["models"]["fit"], "mae_pct": 0.9}
    res |= {"winner": "one", "promoted": {"version": "one", "range": "first"}}
    assert ap.outcome(res) == ("one", "first")


def test_the_second_range_can_pass_where_the_first_is_too_wide() -> None:
    res = {**look(SECOND, coverage=0.95), "winner": None}
    assert ap.outcome(res) == ("fit", "second")
    res["models"]["fit"]["p_point"] = 0.02  # but never without ADR 088's point gate
    assert ap.outcome({**res, "promoted": None}) is None


def test_a_real_look_goes_through_unchanged() -> None:
    """The scorers' own output has every field the apply step needs, and both work out the same outcome."""
    from scripts.analysis_silver_088 import score
    from scripts.analysis_silver_088b import decide, score_second

    df = bars()
    entries = sh.build(sh.fixes_from(rates(df)), sh.World(df), NOW)
    one, two = score(entries, dates=20), score_second(entries, dates=20)
    said = decide(one, two)
    res = {
        "rule_sha256": sh.RULE_SHA256,
        **one,
        "second": {"rule_b_sha256": sh.RULE_B_SHA256, **two},
    }
    got = ap.outcome({**res, "promoted": said})
    assert got == (said and (said["version"], said["range"]))


def test_the_price_run_makes_the_forecast_after_the_rate_and_commits_it() -> None:
    text = (ROOT / ".github/workflows/check-price.yml").read_text("utf-8")
    assert text.index("python -m ml.silver\n") < text.index("run: python -m ml.silver_live\n")
    for f in (sl.FORECAST, sl.LIVE):
        assert f"\n          git add data/{f} || true\n" in text
