"""ADR 088's look runner: counts before the day, one look, saved before it is printed. Invented records only."""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml
from ml import shadow_088 as sh

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import adr088_look_run as run
import look_outcomes as lo
import ops_log

ENV = {"GITHUB_REPOSITORY": "o/r"}


def record(
    path: Path, dates: int, good: bool = True, extra: list | None = None, second: float = 0.005
) -> Path:
    """``dates`` weekdays with two issue times each. Good: the forecast removes most of the move."""
    rng = np.random.default_rng(42)
    entries, d, n = [], date(2027, 1, 4), 0
    while n < dates:
        if d.weekday() < 5:
            n += 1
            for hour in ("01", "09"):
                move = float(rng.normal(0, 0.02))
                miss = (
                    0.006 if len(entries) % 6 == 0 else 0.003
                )  # 33 of 40 rates are inside the ranges, so the narrower one scores better
                guess = {"centre": move + miss if good else 0.0, "half": 0.0051 if good else 0.0256}
                e = {
                    "slot_utc": f"{d}T{hour}:00:00Z",
                    "void": False,
                    "skip": None,
                    "target_date": d.isoformat(),
                    "last": 98765.0,
                    "target": 98765.0 * float(np.exp(move)),
                    **{m: {**guess, "z": 1.0} for m in ("fit", "one", "half")},
                    "hold": {"centre": 0.0, "half": 0.0256, "z": 1.0},
                    "second": {"fit": second, "one": second, "half": second, "hold": 0.0256},
                }
                entries.append(e)
        d += timedelta(days=1)
    rec = {
        "schema_version": 1,
        "rule_sha256": sh.RULE_SHA256,
        "rule_b_sha256": sh.RULE_B_SHA256,
        "entries": entries + (extra or []),
    }
    path.write_text(json.dumps(rec), encoding="utf-8")
    return path


@pytest.fixture
def saved(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    lines: list[str] = []
    monkeypatch.setattr(ops_log, "append_entry", lambda entry, *_a, **_k: lines.append(entry))
    return lines


def test_before_the_day_it_prints_the_count_and_scores_nothing(tmp_path, capsys, saved) -> None:
    path = record(tmp_path / "r.json", 19)
    from scripts import analysis_silver_088 as an

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(an, "score", lambda *_a, **_k: pytest.fail("scored before the look day"))
        assert run.process(path, "", tmp_path, ENV) == 0
    assert capsys.readouterr().out == "adr088-look: counts only, 19 days; the look needs 20\n"
    assert not saved


def test_a_pass_is_saved_then_printed_and_reaches_the_daily_summary(
    tmp_path, capsys, saved
) -> None:
    assert run.process(record(tmp_path / "r.json", 20), "", tmp_path, ENV) == 0
    out = capsys.readouterr().out
    res = json.loads(re.search(r"^ADR088-RESULT (.*)$", out, re.M)[1])
    assert res["winner"] and res["dates"] == 20
    assert res["promoted"] == {"version": "fit", "range": "second"}  # the narrower of two that pass
    assert res["second"]["rule_b_sha256"] == sh.RULE_B_SHA256
    assert "98765" not in out and "slot_utc" not in out + saved[0]
    (line,) = saved
    now = datetime.fromisoformat(json.loads(line)["ts"].replace("Z", "+00:00"))
    (told,) = lo.lines_since(line, None, now + timedelta(hours=1))
    r = res["models"][res["winner"]]
    assert told.startswith(
        "Model look taken (ADR 088, silver forecast read): the silver forecast PASSED, over 20 days: "
        f"{r['mae_pct']:.2f}% miss against {res['models']['hold']['mae_pct']:.2f}% for no change, range held "
    )
    assert "(aim 80%). Details" in told


@pytest.mark.parametrize(
    ("second", "shown"), [(0.005, "second"), (0.002, "first"), (0.02, "first")]
)
def test_the_sentence_gives_the_share_held_by_the_range_that_goes_live(
    tmp_path, capsys, saved, second, shown
) -> None:
    """A second range that holds 0% or 100% of the rates cannot pass, so the first one is shown."""
    path = record(tmp_path / "r.json", 20, second=second)
    assert run.process(path, "", tmp_path, ENV) == 0
    res = json.loads(re.search(r"^ADR088-RESULT (.*)$", capsys.readouterr().out, re.M)[1])
    assert res["promoted"]["range"] == shown
    held = {"first": res["models"], "second": res["second"]["models"]}[shown]["fit"]["coverage"]
    assert f"range held {100 * held:.0f}% (aim 80%)" in saved[0]
    if second != 0.005:
        assert res["second"]["models"]["fit"]["coverage"] != held


def test_a_fail_says_so(tmp_path, capsys, saved) -> None:
    assert run.process(record(tmp_path / "r.json", 20, good=False), "", tmp_path, ENV) == 0
    assert "did not pass and nothing changes, over 20 days: its best version had" in saved[0]
    assert '"winner":null' in capsys.readouterr().out


def test_later_days_do_not_change_the_look(tmp_path, capsys, saved) -> None:
    got = []
    for n in (20, 27):
        assert run.process(record(tmp_path / "r.json", n), "", tmp_path, ENV) == 0
        got.append(re.search(r"^ADR088-RESULT (.*)$", capsys.readouterr().out, re.M)[1])
    assert got[0] == got[1]


def test_a_taken_look_is_announced_once_and_printed_until_it_is_committed(
    tmp_path, capsys, saved
) -> None:
    path = record(tmp_path / "r.json", 20)
    assert run.process(path, "", tmp_path, ENV) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith("ADR088-RESULT ")
    # the next day, with more dates in the record: the same result, and no second announcement
    later = record(tmp_path / "later.json", 21)
    assert run.process(later, saved[0], tmp_path, ENV) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == first and "NEW LOOK" not in out
    (tmp_path / run.RESULT).parent.mkdir(parents=True)
    (tmp_path / run.RESULT).write_text("{}", encoding="utf-8")
    assert run.process(path, "", tmp_path, ENV) == 0
    assert capsys.readouterr().out == "adr088-look: look already taken\n"
    assert len(saved) == 1


def test_an_unreadable_or_unwritable_log_fails_and_prints_no_result(
    tmp_path, capsys, monkeypatch
) -> None:
    path = record(tmp_path / "r.json", 20)
    assert run.process(path, None, tmp_path, ENV) == 1

    def boom(*_a, **_k):
        raise ops_log.OpsLogWriteError("down")

    monkeypatch.setattr(ops_log, "append_entry", boom)
    monkeypatch.setattr(ops_log, "read_remote", boom)
    assert run.process(path, "", tmp_path, ENV) == 1
    assert run.process(path, "", tmp_path, {}) == 1  # not on the runner
    out = capsys.readouterr().out
    assert "ADR088-RESULT" not in out and "miss" not in out


def test_an_error_names_its_type_only(tmp_path, capsys, saved) -> None:
    bad = {"slot_utc": "x", "void": False, "skip": None, "target_date": "2027-01-04"} | {
        m: {"centre": 0.0, "half": 1.0} for m in ("fit", "one", "half", "hold")
    }
    path = record(tmp_path / "r.json", 20, extra=[{**bad, "target": "98765", "last": 1.0}])
    assert run.process(path, "", tmp_path, ENV) == 1
    assert capsys.readouterr().out == "adr088-look: FAILED (TypeError); nothing announced\n"
    assert not saved


def test_the_workflow_takes_the_look_last_from_the_record_it_just_stored() -> None:
    wf = yaml.safe_load((ROOT / ".github/workflows/shadow-088.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["shadow"]["steps"]
    assert steps[-1]["run"] == "python scripts/adr088_look_run.py --record data/adr088_shadow.json"
    assert "shadow_data_branch.py put" in steps[-2]["run"]
    assert set(steps[-1]["env"]) == {"GH_TOKEN", "OPS_LOG_TOKEN"}  # never the data key


def test_the_count_line_is_the_one_the_daily_summary_reads(tmp_path, capsys) -> None:
    run.process(record(tmp_path / "r.json", 3), "", tmp_path, ENV)
    t = datetime.fromisoformat("2027-01-07T13:45:00+00:00")
    assert lo.counts_line(capsys.readouterr().out, t, t + timedelta(hours=1)) == (
        "Tests not finished yet (day counts only, as of 7 Jan): silver forecast 3 of 20 days."
    )
