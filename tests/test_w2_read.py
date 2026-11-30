"""scripts/w2_read.py: the ADR 074 W2 range read is closed before 40 forward days, frozen, and said once."""

from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import look_outcomes as lo
import ops_log
import w2_read as w2

ADR = ROOT / "docs" / "adr" / "074-weakness-shadows-preregistration.md"
WORKFLOW = ROOT / ".github" / "workflows" / "w2-read.yml"


def _record(
    n: int, covered_w2: int = 34, covered_p3: int = 30, ww2: float = 10.0, wp3: float = 10.0
):
    folds = []
    for i in range(n):
        folds.append(
            {
                "d0": f"2026-11-{i + 1:02d}" if i < 30 else f"2026-12-{i - 29:02d}",
                "bucket": "high" if i % 2 else "low",
                "covered_w2": i < covered_w2,
                "covered_p3": i < covered_p3,
                "width_w2": ww2,
                "width_p3": wp3,
            }
        )
    return {"forward_from": "2026-10-31", "folds": folds}


class _Env(dict):
    pass


def _run(record, ops_text, dry=False, recorded=None, monkeypatch=None):
    out = io.StringIO()
    if monkeypatch is not None and recorded is not None:
        monkeypatch.setattr(
            ops_log,
            "record",
            lambda source, title, body, **kw: recorded.append((source, title, body)),
        )
    rc = w2.process(record, ops_text, dry, {}, out)
    return rc, out.getvalue()


def test_the_spec_in_the_script_is_the_adr_074_block_and_hashes_to_its_recorded_value():
    text = ADR.read_text(encoding="utf-8")
    block = json.loads(re.search(r"```json\n(.*?)\n```", text, re.S).group(1))
    assert block == w2.SPEC
    assert w2.spec_hash() == w2.SPEC_SHA256
    assert w2.SPEC_SHA256 in text
    assert (w2.MIN_DAYS, w2.NOMINAL, w2.WIDTH_CAP) == (40, 0.8, 1.1)


def test_before_40_forward_days_only_counts_are_printed_and_nothing_is_read_or_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # folds with NO coverage or width fields: any attempt to compute the read would raise KeyError
    bare = {
        "forward_from": "2026-10-31",
        "folds": [{"d0": f"2026-11-{i:02d}"} for i in range(1, 40)],
    }
    rec: list = []
    rc, text = _run(bare, "", recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and rec == []
    assert "counts only: 39 of 40" in text
    assert "coverage" not in text and "Wilson" not in text and "width" not in text


def test_at_40_days_the_frozen_read_is_computed_and_recorded_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rec: list = []
    rc, text = _run(_record(40), "", recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and len(rec) == 1
    source, title, body = rec[0]
    assert (source, title) == ("dated-looks", "look taken: adr074:w2_range")
    # 34 of 40 = 0.85; Wilson95 contains 0.80; widths equal -> ratio 1.0 <= 1.10: adequate
    assert "W2 range adequate" in body and "coverage 0.85" in body and "n=40" in body
    assert "high: n=20" in body and "low: n=20" in body
    assert "buckets" in text


def test_the_read_says_not_adequate_for_a_narrow_coverage_or_a_wide_range() -> None:
    low_cov = w2.read(_record(40, covered_w2=20))  # 0.5, Wilson well below 0.80
    assert (
        low_cov["verdict"].startswith("W2 range not adequate")
        and "does not contain" in low_cov["verdict"]
    )
    wide = w2.read(_record(40, covered_w2=32, ww2=12.0, wp3=10.0))  # ratio 1.2 > 1.10
    assert (
        wide["verdict"].startswith("W2 range not adequate") and "above the cap" in wide["verdict"]
    )
    both = w2.read(_record(40, covered_w2=20, ww2=12.0))
    assert "does not contain" in both["verdict"] and "above the cap" in both["verdict"]


def test_the_numbers_are_the_frozen_ones() -> None:
    r = w2.read(_record(40, covered_w2=34, covered_p3=30, ww2=11.0, wp3=10.0))
    t = r["total"]
    assert t["n"] == 40 and t["coverage_w2"] == 0.85 and t["coverage_p3"] == 0.75
    assert t["width_ratio_w2_over_p3"] == 1.1 and r["verdict"].startswith("W2 range adequate")
    # the ADR's own context line: 10 of 13 held, Wilson 95% [0.50, 0.92]
    lo_, hi = w2.wilson(10, 13)
    assert (round(lo_, 2), round(hi, 2)) == (0.50, 0.92)


def test_once_only_an_announced_read_computes_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ops = json.dumps({"source": "dated-looks", "title": w2.TITLE, "body": "w2_range: x"})
    rec: list = []
    bare = {"folds": [{"d0": f"d{i}"} for i in range(45)]}  # a read would raise KeyError
    rc, text = _run(bare, ops, recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and rec == [] and "already announced" in text
    assert w2.announced(ops) is True and w2.announced("") is False and w2.announced(None) is None


def test_an_unreadable_ops_log_writes_nothing_it_could_duplicate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rec: list = []
    rc, text = _run(_record(40), None, recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and rec == [] and "unreadable" in text


def test_a_dry_run_proves_the_read_without_writing(monkeypatch: pytest.MonkeyPatch) -> None:
    rec: list = []
    rc, text = _run(_record(40), "", dry=True, recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and rec == [] and "dry run" in text and w2.TITLE in text


def test_a_changed_spec_refuses_to_compute(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(w2.SPEC, "width_cap", 1.5)
    rec: list = []
    rc, text = _run(_record(40), "", recorded=rec, monkeypatch=monkeypatch)
    assert rc == 0 and rec == [] and "REFUSED" in text


def test_a_garbage_record_has_no_folds_and_stays_closed() -> None:
    assert w2.counts("nonsense") == {"n": 0, "need": 40, "open": False}
    assert w2.counts({"folds": "x"})["n"] == 0


def test_the_ops_log_line_reaches_the_next_note_as_one_plain_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime

    written: list = []
    monkeypatch.setattr(
        ops_log, "record", lambda source, title, body, **kw: written.append((source, title, body))
    )
    w2.process(_record(40), "", False, {}, io.StringIO())
    (source, title, body) = written[0]
    entry = json.dumps(
        {"ts": "2027-01-04T08:30:00Z", "source": source, "title": title, "body": body}
    )
    got = lo.lines_since(
        entry, datetime(2027, 1, 3, 14, 35, tzinfo=UTC), datetime(2027, 1, 4, 14, 40, tzinfo=UTC)
    )
    assert len(got) == 1 and got[0].startswith(
        "Model look taken (ADR 074, W2 range read): W2 range adequate"
    )
    assert "\n" not in got[0]


def test_the_workflow_runs_daily_stops_when_announced_and_pushes_nothing() -> None:
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert '- cron: "20 8 * * *"' in wf and "workflow_dispatch:" in wf
    assert wf.index("--check-done") < wf.index("decrypt-data")  # stops before decrypting
    assert "upload-artifact" not in wf and "ntfy" not in wf.lower()
    assert "git push" not in wf and "contents: write" in wf
    assert "scripts/w2_read.py --record data/nextfix_w2_bandbucket_oos.json" in wf
