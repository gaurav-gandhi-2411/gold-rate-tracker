"""scripts/check_price_history_integrity.py -- GG P0 2026-11-05 item 1f (i)-(iii)."""

from __future__ import annotations

import importlib.util
import itertools
import json
import warnings
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_price_history_integrity", REPO / "scripts" / "check_price_history_integrity.py"
)
chk = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(chk)


def _rows(*pairs: tuple[str, int]) -> list[dict]:
    return [{"timestamp": f"{d}T11:30:00.000Z", "22k": v} for d, v in pairs]


def test_unexplained_adjacent_jump_is_flagged_and_an_explained_one_is_not():
    rows = _rows(("2026-05-12", 14097), ("2026-05-13", 14966), ("2026-05-14", 14950))
    assert [m["date"] for m in chk.unexplained_moves(rows, [])] == ["2026-05-13"]
    explained = [{"date": "2026-05-13", "move_pct": 6.16}]
    assert chk.unexplained_moves(rows, explained) == []
    # an explanation of the wrong sign or size does not excuse the move
    assert chk.unexplained_moves(rows, [{"date": "2026-05-13", "move_pct": -6.16}])
    assert chk.unexplained_moves(rows, [{"date": "2026-05-13", "move_pct": 3.0}])


def test_gap_steps_are_not_day_moves_but_published_gaps_are_flagged():
    rows = _rows(("2025-08-08", 9385), ("2025-11-17", 11428), ("2025-11-18", 11450))
    assert chk.unexplained_moves(rows, []) == []  # a 101-day step is not a one-day move...
    assert chk.published_gaps(rows) == [{"from": "2025-08-08", "to": "2025-11-17", "days": 101}]


def test_committed_explanations_are_well_formed_and_an_unexplained_move_never_fails_a_data_pr():
    """Unexplained moves are REPORTED, never blocking (scripts/check_price_history_integrity.py header).

    2026-11-20 and 2026-11-23: this test used to assert `unexplained_moves(...) == []`. A real market
    day beyond 3% (-4.59% on 11-20, -3.4% on 11-23) then failed lint on every data PR, so bot/data-sync
    could not merge and the live page stayed stale for about 16 h and about 21 h. The script's own
    design says a real >3% day must not stop the site's data until someone lists it. check-price still
    records the move in the ops log ("price history needs a look"); this test only warns.
    """
    expl = json.loads((REPO / "data" / "price_move_explanations.json").read_text(encoding="utf-8"))
    assert all({"date", "move_pct", "cause", "evidence"} <= set(e) for e in expl["moves"])
    published = json.loads((REPO / "data" / "ibja_derived_prices.json").read_text(encoding="utf-8"))
    unexplained = chk.unexplained_moves(published, expl["moves"])
    if unexplained:
        warnings.warn(
            f"{len(unexplained)} price move(s) have no entry in data/price_move_explanations.json: "
            f"{[m['date'] for m in unexplained]} (reported in the ops log, not blocking)",
            stacklevel=1,
        )
    # moved here from #3585 once check-price's rebuild landed (#3596): no gap that draws as a jump
    assert chk.published_gaps(published) == []
    assert published[0]["timestamp"] >= "2026-06-01"


def test_a_fresh_real_market_move_in_the_committed_data_warns_and_passes(tmp_path, monkeypatch):
    """The 2026-11-20 case, replayed on a temp tree: a -4.59% day with no explanation must not fail."""
    data = tmp_path / "data"
    data.mkdir()
    days = [date(2026, 11, d) for d in range(1, 20)]
    rows = _rows(*[(d.isoformat(), 12000) for d in days], ("2026-11-20", 11449))  # 12000 -> -4.59%
    (data / "ibja_derived_prices.json").write_text(json.dumps(rows), encoding="utf-8")
    explained = {"date": "2026-06-10", "move_pct": -3.53, "cause": "c", "evidence": "e"}
    (data / "price_move_explanations.json").write_text(
        json.dumps({"moves": [explained]}), encoding="utf-8"
    )
    assert chk.unexplained_moves(rows, [explained]), "the move must really be unexplained here"
    monkeypatch.setitem(globals(), "REPO", tmp_path)  # the test above reads REPO/data
    with pytest.warns(UserWarning, match="no entry in data/price_move_explanations.json"):
        test_committed_explanations_are_well_formed_and_an_unexplained_move_never_fails_a_data_pr()


def test_reference_flags_a_basis_error_and_passes_the_right_basis():
    gold = {date(2026, 6, 8): 4363.4}
    fx = {date(2026, 6, 9): 95.688}
    duty = [{"effective_date": "2026-05-13", "total_duty_pct": 15.0}]
    landed = 4363.4 / 31.1035 * 95.688 * 1.15 * 0.916
    ok = _rows(("2026-06-09", round(landed * 1.01)))
    assert chk.reference_flags(ok, gold, fx, duty) == ([], 1)
    as_24k = _rows(("2026-06-09", round(landed * 24 / 22)))  # 24K published as 22K
    flags, n = chk.reference_flags(as_24k, gold, fx, duty)
    assert n == 1 and flags and flags[0]["ratio"] > 1.06


def test_a_us_market_holiday_before_the_ibja_day_is_not_compared_but_a_weekend_is():
    """2026-11-27 replay: no COMEX close on Thanksgiving (11-26), so the reference for the 11-27
    IBJA rate was the 11-25 close, 2.9% below the next close. The published 11759 was right; the
    check flagged it (ratio 1.0622) on every run. A holiday row is now skipped, not flagged."""
    gold = {date(2026, 11, 24): 3561.9, date(2026, 11, 25): 3535.8, date(2026, 11, 27): 3639.6}
    fx = {date(2026, 11, 25): 92.807, date(2026, 11, 26): 92.238, date(2026, 11, 27): 92.45}
    duty = [{"effective_date": "2026-05-13", "total_duty_pct": 15.0}]
    thanksgiving = _rows(("2026-11-27", 11759))
    assert chk.reference_flags(thanksgiving, gold, fx, duty) == ([], 0)
    # the same rate on an ordinary day IS compared, and a wrong one is still caught
    landed = 3535.8 / 31.1035 * 92.238 * 1.15 * 0.916
    wednesday_after_tuesday = {date(2026, 11, 24): 3535.8}
    row = _rows(("2026-11-25", round(landed * 1.3)))
    flags, n = chk.reference_flags(row, wednesday_after_tuesday, fx, duty)
    assert n == 1 and flags
    # Monday after a normal weekend uses Friday's close
    monday = _rows(("2026-11-30", round(3639.6 / 31.1035 * 92.32 * 1.15 * 0.916)))
    assert chk.reference_flags(monday, gold, {date(2026, 11, 30): 92.32}, duty) == ([], 1)


def test_sample_spans_the_whole_history_and_ends_at_the_latest_rows():
    rows = _rows(*[(f"2026-01-{d:02d}", 10_000 + d) for d in range(1, 32)]) * 1
    rows = rows + _rows(*[(f"2026-03-{d:02d}", 10_000 + d) for d in range(1, 32)])
    s = chk.sample_rows(rows, n=20)
    assert s[0] == rows[0] and s[-1] == rows[-1] and len(s) <= 20 + 1


def test_main_is_report_only_and_says_could_not_verify_without_the_ibja_history(tmp_path, capsys):
    d = tmp_path / "data"
    d.mkdir()
    (d / "price_move_explanations.json").write_text(json.dumps({"moves": []}))
    (d / "ibja_derived_prices.json").write_text(
        json.dumps(_rows(("2025-08-08", 9385), ("2025-11-17", 11428)))
    )
    assert chk.main(["--data-dir", str(d)]) == 0  # report-only: findings never fail the run
    out = capsys.readouterr().out
    assert "COULD NOT VERIFY" in out and "GAP(S)" in out and "FINDINGS" in out
    assert chk.main(["--data-dir", str(d), "--strict"]) == 1


def test_main_flags_an_unexplained_move_in_the_full_history(tmp_path, capsys):
    d = tmp_path / "data"
    d.mkdir()
    pd.DataFrame(
        {
            "date": ["2026-09-23", "2026-09-24"],
            "pm_916": [141000.0, 131000.0],
            "pm_999": [154000.0, 143000.0],
            "pm_750": [115000.0, 107000.0],
        }
    ).to_parquet(d / "ibja_rates.parquet")
    (d / "calibration.json").write_text(json.dumps({"slope": 1.0, "intercept": 0.0}))
    (d / "price_move_explanations.json").write_text(json.dumps({"moves": []}))
    (d / "ibja_derived_prices.json").write_text(json.dumps([]))
    assert chk.main(["--data-dir", str(d)]) == 0
    assert "1 UNEXPLAINED" in capsys.readouterr().out


def test_unreadable_or_malformed_inputs_say_could_not_verify_never_ok(tmp_path, capsys):
    """Verifier on #3595: `{"x":1}` and `[]` printed OK; a missing explanations file crashed."""
    d = tmp_path / "data"
    d.mkdir()
    for published in ('{"x": 1}', "[]", "not json"):
        (d / "ibja_derived_prices.json").write_text(published)
        assert chk.main(["--data-dir", str(d)]) == 0  # no explanations file either: no traceback
        out = capsys.readouterr().out
        assert "(iii) published gaps: COULD NOT VERIFY" in out, out
        assert "(i) moves: COULD NOT VERIFY" in out, out
        assert "-- OK" not in out and out.splitlines()[0].endswith("COULD NOT VERIFY")


def test_reference_with_too_few_comparable_rows_is_not_ok(tmp_path, capsys, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    (d / "price_move_explanations.json").write_text(json.dumps({"moves": []}))
    (d / "ibja_derived_prices.json").write_text(
        json.dumps(_rows(*[(f"2026-06-{n:02d}", 14_000) for n in range(1, 8)]))
    )
    (d / "duty_cbic.json").write_text(json.dumps({"rows": []}))
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))  # nothing to compare
    assert chk.main(["--data-dir", str(d), "--reference"]) == 0
    out = capsys.readouterr().out
    assert "(ii) reference: COULD NOT VERIFY -- only 0/" in out
    assert "(ii) reference: 0 sampled" not in out


def test_check_price_runs_it_blocking_on_gaps_and_basis_errors():
    """Flipped from report-only on 2026-11-14 after 39 clean real runs (standing rule 2026-10-30).
    The step must fail the job (no continue-on-error) and run with --strict; what --strict fails on
    is pinned by the main() tests below."""
    wf = yaml.safe_load((REPO / ".github" / "workflows" / "check-price.yml").read_text("utf-8"))
    steps = [s for j in wf["jobs"].values() for s in j.get("steps", [])]
    mine = [s for s in steps if "check_price_history_integrity.py" in str(s.get("run", ""))]
    assert len(mine) == 1
    assert "continue-on-error" not in mine[0]
    assert "--strict" in mine[0]["run"] and "--reference" in mine[0]["run"]


def _data_with_unexplained_move(d: Path) -> None:
    d.mkdir()
    pd.DataFrame(
        {
            "date": ["2026-09-23", "2026-09-24"],
            "pm_916": [141000.0, 131000.0],
            "pm_999": [154000.0, 143000.0],
            "pm_750": [115000.0, 107000.0],
        }
    ).to_parquet(d / "ibja_rates.parquet")
    (d / "calibration.json").write_text(json.dumps({"slope": 1.0, "intercept": 0.0}))
    (d / "price_move_explanations.json").write_text(json.dumps({"moves": []}))
    published = _rows(*[(f"2026-09-{n:02d}", 13_000 + n) for n in range(1, 25)])
    (d / "ibja_derived_prices.json").write_text(json.dumps(published))


def test_strict_does_not_block_on_an_unexplained_move_alone(tmp_path, capsys):
    # a real >3% market day must not stop the data sync; it goes to the ops log instead
    d = tmp_path / "data"
    _data_with_unexplained_move(d)
    assert chk.main(["--data-dir", str(d), "--strict"]) == 0
    out = capsys.readouterr().out
    assert "1 UNEXPLAINED" in out and "GAP(S)" not in out


def test_strict_does_not_block_on_could_not_verify_alone(tmp_path, capsys):
    d = tmp_path / "data"
    d.mkdir()
    (d / "ibja_derived_prices.json").write_text("not json")
    assert chk.main(["--data-dir", str(d), "--strict"]) == 0
    assert "COULD NOT VERIFY" in capsys.readouterr().out


def test_strict_blocks_on_a_gap_in_the_published_chart_file(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "price_move_explanations.json").write_text(json.dumps({"moves": []}))
    (d / "ibja_derived_prices.json").write_text(
        json.dumps(_rows(("2025-08-08", 9385), ("2025-11-17", 11428)))
    )
    assert chk.main(["--data-dir", str(d), "--strict"]) == 1
    assert chk.main(["--data-dir", str(d)]) == 0  # without --strict it never fails the run


def test_strict_blocks_on_a_reference_basis_error(tmp_path, monkeypatch):
    d = tmp_path / "data"
    _data_with_unexplained_move(d)
    (d / "duty_cbic.json").write_text(json.dumps({"rows": []}))
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))
    monkeypatch.setattr(
        chk, "reference_flags", lambda sample, gold, fx, duty: (["a", "b", "c"], len(sample))
    )
    assert chk.main(["--data-dir", str(d), "--reference", "--strict"]) == 1
    assert chk.main(["--data-dir", str(d), "--reference"]) == 0


def test_strict_does_not_block_on_one_or_two_reference_flags(tmp_path, monkeypatch):
    # one bad yfinance tick flags one row; a real basis error shifts many
    d = tmp_path / "data"
    _data_with_unexplained_move(d)
    (d / "duty_cbic.json").write_text(json.dumps({"rows": []}))
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))
    for flags in (["a"], ["a", "b"]):
        monkeypatch.setattr(
            chk, "reference_flags", lambda sample, gold, fx, duty, f=flags: (f, len(sample))
        )
        assert chk.main(["--data-dir", str(d), "--reference", "--strict"]) == 0


def test_strict_does_not_block_on_flags_when_under_half_the_sample_had_a_reference(
    tmp_path, monkeypatch
):
    d = tmp_path / "data"
    _data_with_unexplained_move(d)
    (d / "duty_cbic.json").write_text(json.dumps({"rows": []}))
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))
    monkeypatch.setattr(
        chk, "reference_flags", lambda sample, gold, fx, duty: (["a", "b", "c", "d"], 0)
    )  # the sample here has 2 rows, so 0 with a reference is under half
    assert chk.main(["--data-dir", str(d), "--reference", "--strict"]) == 0


# ── (iv) silver: invented rates, a fixed premium over an invented world price ──
def _silver_world(n: int = 20):
    days = [date(2026, 3, 2) + timedelta(days=i) for i in range(n * 2)]
    days = [x for x in days if x.weekday() < 5][:n]
    usd = {x: 30.0 + (i % 5) * 0.4 for i, x in enumerate(days)}
    inr = dict.fromkeys(days, 80.0)
    rows = [[b.isoformat(), round(usd[a] * 80.0 * 41)] for a, b in itertools.pairwise(days)]
    return rows, usd, inr


def test_a_silver_day_far_from_both_world_closes_is_flagged_and_a_right_one_is_not() -> None:
    rows, usd, inr = _silver_world()
    assert chk.silver_flags(rows, usd, inr) == ([], 19)
    rows[7][1] = round(rows[7][1] * 1.15)
    flags, n = chk.silver_flags(rows, usd, inr)
    assert n == 19 and [f["date"] for f in flags] == [rows[7][0]]
    # a day that follows the same day's close, not the one before it, is right too
    rows, usd, inr = _silver_world()
    d = date.fromisoformat(rows[7][0])
    usd[d] = usd[d] * 1.12
    rows[7][1] = round(usd[d] * 80.0 * 41)
    assert all(f["date"] != rows[7][0] for f in chk.silver_flags(rows, usd, inr)[0])


def test_the_silver_line_reports_and_never_passes_what_it_could_not_check(
    tmp_path, monkeypatch
) -> None:
    rows, usd, inr = _silver_world()
    monkeypatch.setattr(
        chk, "fetch_reference", lambda _start, metal: (usd, inr) if metal == "SI=F" else None
    )
    f = tmp_path / "silver_history.json"
    assert "COULD NOT VERIFY" in chk.silver_line(tmp_path)[0]  # no file
    f.write_text(json.dumps({"rows": rows}), encoding="utf-8")
    assert chk.silver_line(tmp_path)[0].endswith("-- OK") and chk.silver_line(tmp_path)[1] == 0
    rows[7][1] = round(rows[7][1] * 1.15)
    f.write_text(json.dumps({"rows": rows}), encoding="utf-8")
    assert "1 OFF" in chk.silver_line(tmp_path)[0] and chk.silver_line(tmp_path)[1] == 1
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))
    assert "COULD NOT VERIFY" in chk.silver_line(tmp_path)[0]
    f.write_text(json.dumps({"rows": []}), encoding="utf-8")  # taken down
    assert "no history is published" in chk.silver_line(tmp_path)[0]


def test_a_silver_finding_never_blocks(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(chk, "fetch_reference", lambda *_a: ({}, {}))
    monkeypatch.setattr(chk, "silver_line", lambda _d: ("(iv) silver: 3 OFF", 3))
    monkeypatch.setattr(chk, "_tell_ops", lambda _b: None)
    assert chk.main(["--data-dir", str(tmp_path), "--reference", "--strict"]) == 0
