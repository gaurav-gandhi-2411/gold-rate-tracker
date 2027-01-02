"""analysis.yml's plan job runs `python scripts/analysis_<name>.py --list-shards` with NO third-party packages."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [
    "analysis_range_methods.py",
    "analysis_range_intraday.py",
    "analysis_point_models.py",
    "analysis_premium_decomposition.py",
    "analysis_anchored_p4_r4.py",
    "analysis_unexplained_misses.py",
    "analysis_p3_live_diagnosis.py",
    "analysis_unpublished_evenings.py",
    "analysis_r4c_scale.py",
    "analysis_band_monitor.py",
    "analysis_range_coverage.py",
]


@pytest.mark.parametrize("name", SCRIPTS)
def test_list_shards_works_without_site_packages(name: str) -> None:
    # -S: no site-packages, exactly like the plan job's bare setup-python (numpy is missing there)
    out = subprocess.run(
        [sys.executable, "-S", str(ROOT / "scripts" / name), "--list-shards"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["main"]
