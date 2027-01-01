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


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ops_log, "run_gh", lambda *_a, **_k: (1, "", "no network in tests"))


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


# --- the counts line before ADR 082's looks (GG, 2026-12-27) ---

STAMP = "2026-12-27T18:01:33.4071799Z "
TAKEN = datetime(2026, 12, 27, 18, 1, tzinfo=UTC)
LATER = datetime(2026, 12, 28, 14, 35, tzinfo=UTC)
BANDS = "adr082-look: bands: counts only, 8 paired days; the look needs 15"
P4 = (
    "adr082-look: p4: counts only, after_us_close: 7 paired days, after_morning_rate: 8 paired days; "
    "the P4 look needs 20 in every tested window"
)


def test_the_counts_line_says_how_far_both_tests_are() -> None:
    log = f"{STAMP}{BANDS}\n{STAMP}{P4}\n"
    assert lo.counts_line(log, TAKEN, LATER) == (
        "Tests not finished yet (day counts only, as of 27 Dec): narrower range 8 of 15 days, "
        "P4 forecast 7 of 20 days."
    )


def test_a_taken_look_leaves_the_counts_line_and_two_leave_none() -> None:
    one = f"{STAMP}adr082-look: bands: look already taken\n{STAMP}{P4}\n"
    line = lo.counts_line(one, TAKEN, LATER)
    assert line is not None and "narrower" not in line and "P4 forecast 7 of 20" in line
    new = "ADR082-RESULT bands {}\nadr082-look: bands: NEW LOOK the narrower range PASSED, over 15 days"
    assert lo.counts_line(new, TAKEN, LATER) is None


def test_old_or_reworded_counts_give_no_line() -> None:
    assert lo.counts_line(BANDS, TAKEN, TAKEN + timedelta(days=5)) is None
    assert lo.counts_line(BANDS, LATER, TAKEN) is None  # a run from the future
    assert lo.counts_line(BANDS + " and scored 0.7", TAKEN, LATER) is None


def _gh(log: str) -> object:
    def fake(args: list[str], **_k: object) -> tuple[int, str, str]:
        path = args[0]
        assert 0 < float(str(_k["timeout"])) <= 20
        if "shadow-088.yml/runs" in path or "shadow-090.yml/runs" in path:
            return 1, "", "no such workflow"
        if "adr082-look.yml/runs" in path:
            assert "status=completed" in path and "branch=master" in path and "per_page=1" in path
            return (
                0,
                json.dumps({"workflow_runs": [{"id": 5, "created_at": "2026-12-27T18:01:02Z"}]}),
                "",
            )
        if path.endswith("actions/runs/5/jobs"):
            return 0, json.dumps({"jobs": [{"id": 9}]}), ""
        assert path.endswith("actions/jobs/9/logs")
        return 0, log, ""

    return fake


def test_main_writes_the_counts_line_even_when_the_ops_log_is_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise ops_log.OpsLogWriteError("down")

    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(ops_log, "run_gh", _gh(f"{STAMP}{BANDS}\n{STAMP}{P4}\n"))
    monkeypatch.setattr(ops_log, "read_remote", boom)
    out = tmp_path / "looks.txt"
    assert lo.main(["--out", str(out), "--now", LATER.isoformat()]) == 0
    assert gd.read_looks(out) == [
        "Tests not finished yet (day counts only, as of 27 Dec): narrower range 8 of 15 days, P4 forecast 7 of 20 days."
    ]


@pytest.mark.parametrize(
    "answer",
    [
        (1, "", "x"),
        (0, "not json", ""),
        (0, "{}", ""),
        (0, '{"workflow_runs": []}', ""),
        (0, '{"workflow_runs": [{"id": null, "created_at": "2026-12-27T18:01:02Z"}]}', ""),
        (0, '{"workflow_runs": [{"id": Infinity, "created_at": "2026-12-27T18:01:02Z"}]}', ""),
    ],
)
def test_no_answer_from_github_gives_no_counts_line(
    answer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ops_log, "run_gh", lambda *_a, **_k: answer)
    assert lo.read_counts("o/r", LATER) is None


def test_the_window_that_is_still_short_is_the_one_counted() -> None:
    one = P4.replace("after_us_close: 7 paired days, ", "").replace(": 8 ", ": 19 ")
    line = lo.counts_line(one, TAKEN, LATER)
    assert line is not None and "P4 forecast 19 of 20 days" in line


def test_the_date_is_the_indian_one() -> None:
    late = datetime(2026, 12, 27, 18, 45, tzinfo=UTC)
    line = lo.counts_line(BANDS, late, LATER)
    assert line is not None and "as of 28 Dec" in line


@pytest.mark.parametrize("bad", ["8 (0.71 inside)", "PASSED", "\u0668", "9" * 40, ""])
def test_only_a_short_plain_number_can_reach_the_note(bad: str) -> None:
    assert lo.counts_line(BANDS.replace("only, 8 ", f"only, {bad} "), TAKEN, LATER) is None
    assert lo.counts_line(P4.replace("close: 7 ", f"close: {bad} "), TAKEN, LATER) is None


def test_a_look_taken_in_a_run_that_then_failed_is_not_listed_as_unfinished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log = "adr082-look: bands: NEW LOOK the narrower range PASSED, over 15 days\nadr082-look: p4: FAILED (ValueError)\n"
    monkeypatch.setattr(ops_log, "run_gh", _gh(log))
    assert lo.read_counts("o/r", LATER) is None


def test_a_log_that_could_not_be_fetched_gives_no_line(monkeypatch: pytest.MonkeyPatch) -> None:
    whole = _gh(BANDS)

    def fake(args: list[str], **k: object) -> tuple[int, str, str]:
        rc, out, err = whole(args, **k)  # type: ignore[operator]
        return (1 if args[0].endswith("/logs") else rc), out, err

    monkeypatch.setattr(ops_log, "run_gh", fake)
    assert lo.read_counts("o/r", LATER) is None


def test_a_log_with_colour_codes_that_gh_refuses_is_asked_for_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 2026-12-28: the runner's gh refused the job log, so the note had no counts line and nobody was told
    whole = _gh(f"\x1b[36;1mrun\x1b[0m\n{STAMP}{BANDS}\n{STAMP}{P4}\n")
    refusal = f"the response {lo.ESCAPE_REFUSAL}; use {lo.ESCAPE_FLAG}"

    def fake(args: list[str], **k: object) -> tuple[int, str, str]:
        if args[0].endswith("/logs") and lo.ESCAPE_FLAG not in args:
            return 1, "", refusal
        return whole(args, **k)  # type: ignore[operator]

    monkeypatch.setattr(ops_log, "run_gh", fake)
    line = lo.read_counts("o/r", LATER)
    assert line is not None and "narrower range 8 of 15 days, P4 forecast 7 of 20 days" in line


def test_a_missing_counts_line_says_why_in_the_job_log(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ops_log, "run_gh", lambda *_a, **_k: (1, "", "gh: Not Found (HTTP 404)"))
    assert lo.read_counts("o/r", LATER) is None
    assert "adr082-look.yml/runs: gh: Not Found (HTTP 404)" in capsys.readouterr().out
    monkeypatch.setattr(ops_log, "run_gh", lambda *_a, **_k: (0, "not json", ""))
    assert lo.read_counts("o/r", LATER) is None
    assert "unexpected answer from GitHub" in capsys.readouterr().out


# --- the silver forecast's count (GG, 2026-12-29) ---


def _silver_log(entries: int = 14, days: int = 7) -> str:
    """The line the ADR 088 writer really logs: its own count_summary, through its own format string."""
    import ast

    tree = ast.parse((ROOT / "ml" / ("shadow" + "_088.py")).read_text(encoding="utf-8"))
    formats = [
        n.args[0].value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "info"
        and isinstance(n.args[0], ast.Constant)
    ]
    assert len(formats) == 1
    summary = next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "count_summary"
    )
    returned = next(n.value for n in ast.walk(summary) if isinstance(n, ast.Return))
    assert isinstance(returned, ast.Dict)
    keys = [k.value for k in returned.keys if isinstance(k, ast.Constant)]
    values = {"entries": entries, "dates": days, "needed": 20, "skipped": {"no_bar": 2}, "void": 1}
    assert set(keys) == set(values)
    return f"{STAMP}INFO:x:{formats[0] % json.dumps({k: values[k] for k in keys})}\n"


def test_the_silver_count_is_read_from_what_its_job_really_logs() -> None:
    assert lo.counts_line(_silver_log(), TAKEN, LATER) == (
        "Tests not finished yet (day counts only, as of 27 Dec): silver forecast 7 of 20 days."
    )
    none_yet = lo.counts_line(_silver_log(0, 0), TAKEN, LATER)
    assert none_yet is not None and "silver forecast 0 of 20 days" in none_yet


@pytest.mark.parametrize("bad", ["-3", "0.71", "PASSED", "\u0668", "9" * 40, ""])
def test_nothing_but_a_short_number_of_silver_days_can_reach_the_note(bad: str) -> None:
    log = _silver_log()
    assert '"dates": 7' in log
    assert lo.counts_line(log.replace('"dates": 7', f'"dates": {bad}'), TAKEN, LATER) is None


def _shop_log(days: int = 7) -> str:
    """The line ADR 090's writer really logs, from its own counting function."""
    from ml import shadow_090 as sh

    good = {str(a): {"candidate": 1} for a in sh.AGES}
    entries = [
        {
            "target_at": f"2027-01-{d + 2:02d}T05:00:00Z",
            "ages": good,
            **({"real": {}} if d < 2 else {}),
        }
        for d in range(days)
    ]
    counts = sh.count_summary({"entries": entries})
    source = (ROOT / "ml" / "shadow_090.py").read_text(encoding="utf-8")
    assert source.count('logger.info("ADR 090 shadow: %s", json.dumps(counts))') == 1
    return f"{STAMP}INFO:x:ADR 090 shadow: {json.dumps(counts)}\n"


def test_the_shop_count_is_read_from_what_its_job_really_logs() -> None:
    line = lo.counts_line(_shop_log(), TAKEN, LATER)
    assert line is not None and line.endswith(
        "shop price while the laptop is off 7 of 120 days, 2 of 20 real gaps."
    )
    spoiled = _shop_log().replace('"days": 7', '"days": 0.71')
    assert lo.counts_line(spoiled, TAKEN, LATER) is None


def test_the_note_gets_a_line_from_each_job_and_one_failing_does_not_lose_the_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(args: list[str], **_k: object) -> tuple[int, str, str]:
        path = args[0]
        for n, (name, log) in enumerate(logs.items(), start=1):
            if f"{name}/runs" in path:
                run = {"id": n, "created_at": "2026-12-27T18:01:02Z"}
                return (0, json.dumps({"workflow_runs": [run]}), "") if log else (1, "", "down")
            if path.endswith(f"actions/runs/{n}/jobs"):
                return 0, json.dumps({"jobs": [{"id": n}]}), ""
            if path.endswith(f"actions/jobs/{n}/logs"):
                return 0, log, ""
        raise AssertionError(path)

    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(ops_log, "run_gh", fake)
    monkeypatch.setattr(ops_log, "read_remote", lambda repo: ("sha", ""))
    out = tmp_path / "looks.txt"
    head = "Tests not finished yet (day counts only, as of 27 Dec): "
    gold = f"{head}narrower range 8 of 15 days, P4 forecast 7 of 20 days."
    silver = f"{head}silver forecast 7 of 20 days."
    shop = f"{head}shop price while the laptop is off 7 of 120 days, 2 of 20 real gaps."
    gold_log = f"{STAMP}{BANDS}\n{STAMP}{P4}\n"
    for g, s, m, expected in (
        (gold_log, _silver_log(), _shop_log(), [gold, silver, shop]),
        ("", _silver_log(), "", [silver]),
        (gold_log, "", _shop_log(), [gold, shop]),
    ):
        logs = {"adr082-look.yml": g, "shadow-088.yml": s, "shadow-090.yml": m}
        assert lo.main(["--out", str(out), "--now", LATER.isoformat()]) == 0
        assert gd.read_looks(out) == expected
