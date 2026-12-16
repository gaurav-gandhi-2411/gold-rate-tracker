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
    "analysis_r4c_scale.py",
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


# Why (2026-12-17): the list above is hand-kept, so a new analysis registered in analysis.yml was never
# checked; analysis_hourly_live_replay.py imported pandas first and its first CI run failed in the plan
# job (run 49890774870). Every option is now read from analysis.yml. The two below were already broken
# when this test was written; they are named, not skipped silently, so the list can only shrink.
KNOWN_BROKEN = {
    "chronos_m4": "no scripts/analysis_chronos_m4.py exists",
    "nowcast": "imports numpy before --list-shards",
}


def _options() -> list[str]:
    import re

    yml = (ROOT / ".github" / "workflows" / "analysis.yml").read_text(encoding="utf-8")
    block = yml.split("options:", 1)[1].split("\n\n", 1)[0]
    return re.findall(r"^\s+- ([a-z0-9_]+)\s*$", block, re.MULTILINE)


def test_the_option_list_is_read_and_the_known_broken_are_still_options() -> None:
    opts = _options()
    assert len(opts) >= 20 and "hourly_live_replay" in opts
    assert set(KNOWN_BROKEN) <= set(opts)


@pytest.mark.parametrize("option", [o for o in _options() if o not in KNOWN_BROKEN])
def test_every_registered_analysis_lists_shards_without_site_packages(option: str) -> None:
    script = ROOT / "scripts" / f"analysis_{option}.py"
    assert script.exists(), f"analysis.yml offers {option} but {script.name} does not exist"
    out = subprocess.run(
        [sys.executable, "-S", str(script), "--list-shards"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    shards = json.loads(out.stdout)
    assert isinstance(shards, list) and shards and all(isinstance(s, str) for s in shards)
