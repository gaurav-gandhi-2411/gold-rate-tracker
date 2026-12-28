"""ADR 082 effect guard: the forward shadow is written and read by nobody before its look.

Same shape as tests/test_adr076_effect_guard.py: an explicit list of everything that may name the
shadow, so a scorer added later has to be added here by the PR that adds it, after the look rule."""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAMES = re.compile(r"adr082_shadow|shadow_082|experiment_family_082")
# Everything that may mention the shadow record, its writer or its frozen rule.
ALLOWED = {
    "ml/shadow_082.py",
    "ml/experiment_family_082.py",
    "tests/test_shadow_082.py",
    "tests/test_adr082_experiment_family.py",
    "tests/test_adr082_effect_guard.py",
    "tests/test_data_crypt.py",
    "tests/test_adr076_effect_guard.py",
    "tests/test_adr080_experiment_family.py",  # its inert-module allow-list names the writer
    "scripts/data_crypt.py",
    ".github/workflows/check-price.yml",
    ".gitignore",
    "docs/adr/082-forward-shadow-of-p4-and-premium-aware-bands.md",
    "docs/AUTONOMY_LOG.md",
    "docs/FOR_GG.md",
    "docs/analysis/ADR082_REGISTRATION_2026-12.md",
    # The one look (GG 2026-12-20, Interpretation 1): it refuses before 15 paired days. Only adr082-look.yml
    # runs it (tests/test_adr082_promotion.py pins both).
    "scripts/look_adr082.py",
    "tests/test_look_adr082.py",
    ".github/workflows/adr082-look.yml",
    "tests/test_adr082_promotion.py",
    # The live path prepared before the looks, OFF (tests/test_adr082_live.py pins that it reads nothing
    # while no look has passed). Naming it here is GG's decision: that is why its PR is GG's to merge.
    "ml/adr082_live.py",
    "tests/test_adr082_live.py",
}
# Words that mean "compute an effect or a score": none may appear as a function name in the writer.
SCORING_WORDS = ("score", "mae", "winkler", "coverage", "wilson", "diebold", "p_value", "dm_")


def _tracked_text_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    return [
        p
        for p in out
        if p
        and p.endswith((".py", ".yml", ".yaml", ".md", ".json", ".txt", ".toml", ".gitignore"))
        and not p.startswith(("data/", "reports/"))
    ]


def test_only_the_registered_files_name_the_shadow() -> None:
    found = set()
    for p in _tracked_text_files():
        path = ROOT / p
        if path.is_file() and NAMES.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.add(p)
    # Files not yet created (docs) are allowed to be absent; unknown extra readers are not.
    assert found <= ALLOWED, sorted(found - ALLOWED)


def test_no_module_imports_the_writer_except_its_own_tests() -> None:
    importers = []
    for p in _tracked_text_files():
        if not p.endswith(".py") or p in ("ml/shadow_082.py", "tests/test_shadow_082.py"):
            continue
        tree = ast.parse((ROOT / p).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "")] + [f"{node.module}.{a.name}" for a in node.names]
            if any(n.endswith(("shadow_082", "experiment_family_082")) for n in names):
                importers.append(p)
    assert set(importers) <= {
        "tests/test_adr082_experiment_family.py",
        "ml/adr082_live.py",
        "tests/test_adr082_live.py",
        "tests/test_adr082_promotion.py",
    }, importers


def test_the_live_path_is_off_until_a_look_passes() -> None:
    from tests.test_adr082_promotion import committed_winners, switches

    band, on, p4, flag = switches(ROOT)
    bands, windows = committed_winners(ROOT)
    assert band is None or [band] == bands
    assert set(p4) <= set(windows)
    assert (on is not None) == (band is not None)
    assert not flag or band is not None


def test_the_writer_defines_no_scoring_function() -> None:
    tree = ast.parse((ROOT / "ml" / "shadow_082.py").read_text(encoding="utf-8"))
    bad = [
        n.name
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and any(w in n.name.lower() for w in SCORING_WORDS)
    ]
    assert not bad, bad


def test_the_writer_never_touches_the_live_forecast_or_the_page() -> None:
    src = (ROOT / "ml" / "shadow_082.py").read_text(encoding="utf-8")
    for live in ("forecast.json", "prices.json", "next_fix", "calibration.json", "app.js"):
        assert live not in src, live


def test_the_workflow_step_is_non_blocking_and_runs_only_the_writer() -> None:
    wf = yaml.safe_load((ROOT / ".github/workflows/check-price.yml").read_text(encoding="utf-8"))
    steps = [s for s in wf["jobs"]["check"]["steps"] if "ADR 082" in str(s.get("name", ""))]
    assert len(steps) == 1
    assert steps[0]["continue-on-error"] is True
    assert steps[0]["run"].strip() == "python -m ml.shadow_082"
