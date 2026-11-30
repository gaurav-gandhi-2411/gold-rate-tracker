"""scripts/look_outcomes.py: a taken look's verdict reaches the next daily note in one plain line."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import dated_look_record as dlr
import look_outcomes as lo
import ops_log

_spec = importlib.util.spec_from_file_location("gg_digest_lo", ROOT / "scripts" / "gg_digest.py")
gd = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(gd)

LOOK_AT = datetime(2026, 12, 7, 7, 30, tzinfo=UTC)
NOW = datetime(2026, 12, 7, 14, 40, tzinfo=UTC)
PREV = datetime(2026, 12, 6, 14, 35, tzinfo=UTC)  # the previous note


def _entry(title: str, body: str, ts: datetime = LOOK_AT, source: str = lo.SOURCE) -> str:
    return json.dumps(
        {"ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source, "title": title, "body": body}
    )


def _simulated_look(monkeypatch: pytest.MonkeyPatch, window: str) -> str:
    """A completed look through the REAL announcer (dated_look_record.process), its ops-log write
    captured: returns the ops-log text that write would have produced."""
    written: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        ops_log, "record", lambda source, title, body, **kw: written.append((source, title, body))
    )
    report = {
        "windows": {
            window: {
                "window": window,
                "look_day": "2026-12-07",
                "verdict": "look of 2026-12-07: pass on beta 1.0 (a, b, c all hold)",
                "effect": {
                    "a_bootstrap_ci_below_0": {"change_pct": -20.0, "ci95": [-30, -5], "n": 20},
                    "b_dm_one_sided": {"dm_p_one_sided": 0.01, "alpha": 0.025},
                    "c_range_coverage": {"coverage": 0.8, "wilson95": [0.6, 0.9]},
                },
            }
        }
    }
    assert dlr.process(report, "076", "", False, {}, io.StringIO()) == 0
    assert len(written) == 1
    s, t, b = written[0]
    return _entry(t, b, source=s)


def test_a_simulated_completed_look_becomes_one_plain_line_in_the_next_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ops = _simulated_look(monkeypatch, "after_morning_rate")
    lines = lo.lines_since(ops, PREV, NOW)
    assert lines == [
        "Model look taken (ADR 076, morning window): look of 2026-12-07: pass on beta 1.0 "
        "(a, b, c all hold). Details are in the ops log."
    ]
    # through the note itself: the line is appended after the five gold-price lines, once
    f = tmp_path / "looks.txt"
    f.write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
    spec = importlib.util.spec_from_file_location(
        "test_gg_digest_fixture", ROOT / "tests" / "test_gg_digest.py"
    )
    fixture = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(fixture)  # the same fixture root the note tests use
    (tmp_path / "r").mkdir()
    root = fixture._repo(tmp_path / "r")
    base = gd.daily(root, datetime(2026, 11, 5, 21, 0, tzinfo=UTC)).splitlines()
    with_look = gd.daily(
        root, datetime(2026, 11, 5, 21, 0, tzinfo=UTC), gd.read_looks(f)
    ).splitlines()
    assert with_look[:-1] == base and with_look[-1] == lines[0] and len(with_look) == 6
    assert "\n" not in lines[0]


def test_a_look_is_in_exactly_one_note() -> None:
    ops = _entry("look taken: adr077:after_afternoon_rate", "after_afternoon_rate: no pass; x")
    assert len(lo.lines_since(ops, PREV, NOW)) == 1
    after = NOW  # the next note starts here: the same look is older than its floor
    assert lo.lines_since(ops, after, NOW + timedelta(days=1)) == []


def test_no_previous_note_looks_back_36_hours_and_never_misses() -> None:
    ops = _entry("look taken: adr076:after_morning_rate", "after_morning_rate: pass")
    assert len(lo.lines_since(ops, None, LOOK_AT + timedelta(hours=35))) == 1
    assert lo.lines_since(ops, None, LOOK_AT + timedelta(hours=37)) == []


def test_other_sources_titles_garbage_and_future_stamps_are_ignored() -> None:
    ops = "\n".join(
        [
            _entry("look taken: adr076:after_morning_rate", "x", source="ci-health"),
            _entry("look taken: adr076:after_us_close", "x"),
            _entry("something else", "x"),
            "not json",
            _entry("look taken: adr076:after_morning_rate", "x", ts=NOW + timedelta(hours=3)),
            json.dumps({"source": lo.SOURCE, "title": "look taken: adr076:after_morning_rate"}),
        ]
    )
    assert lo.lines_since(ops, PREV, NOW) == []


def test_at_most_three_lines_oldest_first() -> None:
    ops = "\n".join(
        _entry(f"look taken: adr0{n}:after_morning_rate", "w: v", ts=LOOK_AT + timedelta(minutes=n))
        for n in (76, 77)
    )
    got = lo.lines_since(ops, PREV, NOW)
    assert [g.split(",")[0] for g in got] == [
        "Model look taken (ADR 076",
        "Model look taken (ADR 077",
    ]


def test_an_unreadable_ops_log_writes_an_empty_file_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys
) -> None:
    def boom(repo: str):
        raise ops_log.OpsLogWriteError("read failed")

    monkeypatch.setattr(ops_log, "read_remote", boom)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    out = tmp_path / "looks.txt"
    assert lo.main(["--out", str(out), "--now", NOW.isoformat()]) == 0
    assert out.read_text(encoding="utf-8") == "" and "unreadable" in capsys.readouterr().out


def test_main_reads_the_ops_log_and_writes_the_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ops = _entry("look taken: adr076:after_morning_rate", "after_morning_rate: pass; n=20")
    monkeypatch.setattr(ops_log, "read_remote", lambda repo: ("sha", ops))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    out = tmp_path / "looks.txt"
    assert lo.main(["--since", PREV.isoformat(), "--out", str(out), "--now", NOW.isoformat()]) == 0
    assert out.read_text(encoding="utf-8").count("\n") == 1
    assert "pass. Details" in out.read_text(encoding="utf-8")


def test_the_digest_workflow_runs_it_before_the_note_and_cannot_fail_the_run() -> None:
    wf = (ROOT / ".github" / "workflows" / "daily-digest.yml").read_text(encoding="utf-8")
    steps = wf.split("      - name:")
    mine = [s for s in steps if "scripts/look_outcomes.py" in s]
    assert len(mine) == 1 and "continue-on-error: true" in mine[0]
    assert "ntfy" not in mine[0].lower()
    assert wf.index("look_outcomes.py") < wf.index("gg_digest.py daily")
    assert '--looks "${RUNNER_TEMP}/looks.txt"' in wf


def test_a_missing_look_file_adds_nothing(tmp_path: Path) -> None:
    assert gd.read_looks(None) == [] and gd.read_looks(tmp_path / "absent.txt") == []
