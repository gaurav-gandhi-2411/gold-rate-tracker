"""scripts/dated_look_record.py: a taken look is announced once, and a finished ADR stops the daily job."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import dated_look_record as dlr
import ops_log

AFTERNOON = "after_afternoon_rate"
MORNING = "after_morning_rate"


def _taken(window: str) -> dict:
    return {
        "window": window,
        "look_day": "2026-12-07",
        "verdict": "look of 2026-12-07: pass on beta 1.0 (a, b, c all hold)",
        "effect": {
            "a_bootstrap_ci_below_0": {
                "pass": True,
                "change_pct": -20.0,
                "ci95": [-30.0, -5.0],
                "n": 20,
            },
            "b_dm_one_sided": {"pass": True, "dm_p_one_sided": 0.01, "alpha": 0.025},
            "c_range_coverage": {"pass": True, "coverage": 0.8, "wilson95": [0.6, 0.9]},
        },
    }


def _counts(window: str) -> dict:
    return {
        "window": window,
        "look_day": None,
        "verdict": "counts only (17/20 resolved base fixes)",
    }


def _ops(*titles: str) -> str:
    return "\n".join(
        json.dumps({"ts": "2026-12-07T07:30:00Z", "source": dlr.SOURCE, "title": t, "body": "b"})
        for t in titles
    )


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    calls: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        ops_log, "record", lambda source, title, body, **kw: calls.append((source, title, body))
    )
    return calls


def _run(report: dict, ops_text: str | None, recorded, dry: bool = False, adr: str = "076") -> str:
    out = io.StringIO()
    assert dlr.process(report, adr, ops_text, dry, {}, out) == 0
    return out.getvalue()


def test_the_look_taken_by_hand_before_the_schedule_counts_as_announced(recorded) -> None:
    report = {"windows": {AFTERNOON: _taken(AFTERNOON), MORNING: _counts(MORNING)}}
    text = _run(report, "", recorded)
    assert (
        recorded == []
    )  # the afternoon look of 2026-11-25 (run 45653839030) is not announced again
    assert "look already announced" in text and "17/20" in text


def test_a_new_look_is_announced_once_with_its_aggregates(recorded) -> None:
    report = {"windows": {AFTERNOON: _taken(AFTERNOON), MORNING: _taken(MORNING)}}
    _run(report, "", recorded)
    assert [c[1] for c in recorded] == ["look taken: adr076:after_morning_rate"]
    body = recorded[0][2]
    assert "change -20.0%" in body and "p=0.01" in body and "coverage 0.8" in body
    assert recorded[0][0] == "dated-looks"
    # the next daily run finds its own ops-log entry and says nothing
    recorded.clear()
    _run(report, _ops("look taken: adr076:after_morning_rate"), recorded)
    assert recorded == []


def test_adr_077_has_nothing_pre_announced_and_keys_do_not_cross(recorded) -> None:
    report = {"windows": {MORNING: _taken(MORNING), AFTERNOON: _counts(AFTERNOON)}}
    _run(report, _ops("look taken: adr076:after_morning_rate"), recorded, adr="077")
    assert [c[1] for c in recorded] == ["look taken: adr077:after_morning_rate"]


def test_a_dry_run_writes_nothing(recorded) -> None:
    report = {"windows": {MORNING: _taken(MORNING), AFTERNOON: _counts(AFTERNOON)}}
    text = _run(report, "", recorded, dry=True)
    assert recorded == [] and "would record look taken: adr076:after_morning_rate" in text


def test_an_unreadable_ops_log_or_report_writes_nothing_it_could_duplicate(recorded) -> None:
    report = {"windows": {MORNING: _taken(MORNING)}}
    assert "unreadable" in _run(report, None, recorded)
    assert "unreadable" in _run({}, "", recorded)
    assert recorded == []


def test_a_refused_look_announces_nothing(recorded) -> None:
    text = _run(
        {"windows": {MORNING: _taken(MORNING)}, "refused": "rule hash"}, "", recorded, adr="077"
    )
    assert recorded == [] and "refused" in text


def test_the_counts_line_goes_to_the_job_summary(tmp_path: Path, recorded) -> None:
    summary = tmp_path / "s.md"
    out = io.StringIO()
    dlr.process(
        {"windows": {MORNING: _counts(MORNING)}},
        "076",
        "",
        False,
        {"GITHUB_STEP_SUMMARY": str(summary)},
        out,
    )
    assert "ADR 076 look status" in summary.read_text(encoding="utf-8")
    assert "17/20" in summary.read_text(encoding="utf-8")


def test_check_done_is_zero_only_when_every_window_is_announced() -> None:
    both = _ops("look taken: adr076:after_morning_rate")  # afternoon is pre-announced
    assert dlr.check_done("076", both) == 0
    assert dlr.check_done("076", "") == 1  # morning not yet
    assert dlr.check_done("077", both) == 1  # 077 has nothing announced
    assert dlr.check_done("077", None) == 2  # unreadable: the job runs the look as usual
    full077 = _ops(
        "look taken: adr077:after_morning_rate", "look taken: adr077:after_afternoon_rate"
    )
    assert dlr.check_done("077", full077) == 0


def test_other_sources_and_garbage_lines_are_ignored() -> None:
    text = "not json\n" + json.dumps(
        {"source": "heartbeat", "title": "look taken: adr076:after_morning_rate"}
    )
    assert dlr.announced_keys(text, "076") == {"adr076:after_afternoon_rate"}


def test_the_windows_match_the_look_script() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "cap_for_windows", ROOT / "scripts" / "check_adr066_promotion.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cap_for_windows"] = mod
    spec.loader.exec_module(mod)
    assert dlr.WINDOWS == mod.WINDOWS
