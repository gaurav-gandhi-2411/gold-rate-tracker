"""ADR 082 R4c scale constant k on synthetic data: the rank rule, the cut-off, and the 80% property."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
from scripts import analysis_anchored_p4_r4 as ap
from scripts import analysis_r4c_scale as rs

from tests.test_analysis_anchored_p4_r4 import _world

FAR = datetime(2100, 1, 1, tzinfo=UTC)


def _rows(**kw):
    events, known, logp, gts, gv = _world(**kw)
    slow, fast = ap.hourly_features(known, logp)
    return ap.score(ap.build_origins(events, known, logp, slow, fast, gts, gv))


def test_rank_quantile_uses_the_ceil_rule() -> None:
    z = np.arange(1.0, 11.0)  # n = 10: ceil(0.8 x 11) = 9th smallest
    assert rs.rank_quantile(z) == 9.0
    assert rs.rank_quantile(np.array([5.0])) == 5.0


def test_k_makes_the_in_sample_hit_rate_about_80_percent() -> None:
    rows = _rows(prem_sd=0.01)
    res = rs.calibrate(rows, FAR)
    assert res["ready"] and res["k"] > 0
    cov = res["tables"]["all"]["coverage_R4c_in_sample"]
    assert 0.79 <= cov <= 0.82
    lo, hi = res["k_bootstrap95_by_fix"]
    assert lo <= res["k"] <= hi


def test_nothing_at_or_after_the_cutoff_is_used() -> None:
    rows = _rows(prem_sd=0.01)
    cut = datetime.fromtimestamp(sorted(o["ft"] for o in rows)[len(rows) // 2], UTC)
    res = rs.calibrate(rows, cut)
    assert res["ready"]
    assert datetime.fromisoformat(res["last_target_fix_used"]) < cut
    assert res["origins"] < len(rows)


def test_too_few_origins_is_not_ready() -> None:
    assert rs.calibrate(_rows(prem_sd=0.01)[:20], FAR) == {"ready": False, "n": 20}
