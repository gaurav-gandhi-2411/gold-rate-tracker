"""scripts/p3_coverage_recount.py: Wilson interval recomputed from the counts, read-only."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import p3_coverage_recount as rc
from ml.metrics import wilson_confidence_interval


def test_wilson_matches_the_repo_implementation_and_the_logged_p3_interval():
    lo, hi = rc.wilson(19, 28)
    x_lo, x_hi = wilson_confidence_interval(19, 28)
    assert abs(lo - x_lo) < 1e-3 and abs(hi - x_hi) < 1e-3  # z differs in the 4th decimal only
    # the interval logged on 11-26 for 19 of 28 days
    assert round(lo, 3) == 0.493 and round(hi, 3) == 0.821


def test_wilson_edges_stay_inside_zero_one():
    lo, hi = rc.wilson(0, 10)
    assert lo >= 0.0 and hi < 1.0
    lo, hi = rc.wilson(10, 10)
    assert lo > 0.0 and hi <= 1.0 + 1e-12


def test_unreadable_records_say_cannot_recount_never_a_pass(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(rc, "FOLDS", tmp_path / "missing.json")
    assert rc.main([]) == 2
    assert "cannot recount" in capsys.readouterr().out


def test_workflow_step_is_non_blocking_and_read_only():
    wf = (ROOT / ".github/workflows/ibja-store-counts.yml").read_text(encoding="utf-8")
    step = wf.split("Recount P3 live coverage")[1]
    assert "continue-on-error: true" in step.split("run:")[0]
    assert "contents: write" not in wf and "upload-artifact" not in wf
