"""ADR 088 effect guard: the forward record is written and read by nobody before its first read.

Same shape as tests/test_adr085_effect_guard.py: an explicit list of everything that may name the record, so a
reader added later has to be added here by the PR that adds it, after the first-read rule."""

from __future__ import annotations

import ast
import re
import shlex
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAMES = re.compile(r"adr088_shadow|shadow_088|experiment_family_088")
# Everything that may mention the record, its writer or its frozen rule.
ALLOWED = {
    "ml/shadow_088.py",
    "ml/experiment_family_088.py",
    "ml/experiment_family_088b.py",  # addendum 1, frozen the same way
    "scripts/analysis_silver_088.py",  # the backtest, on data before the registration; reads no record
    "scripts/adr088_look_run.py",  # the one look: counts only before 20 dates
    "ml/silver_live.py",  # the live path, off until the look passes; never opens the record (below)
    "scripts/apply_adr088_look.py",  # carries out a committed look
    "tests/test_adr088_look_run.py",
    "tests/test_silver_live.py",
    "scripts/analysis_silver_088b.py",  # the same for addendum 1
    "tests/test_shadow_088.py",
    "tests/test_adr088_effect_guard.py",
    "tests/test_silver.py",  # its list of the files that may read the silver store
    "tests/test_adr080_experiment_family.py",  # its inert-module allow-list names the writer
    "scripts/data_crypt.py",
    ".github/workflows/shadow-088.yml",
    ".gitignore",
    "docs/adr/088-silver-forecast.md",
    "docs/AUTONOMY_LOG.md",
    "docs/FOR_GG.md",
}
# Words that mean "compute an effect or a score": none may appear as a function name in the writer.
SCORING_WORDS = ("score", "mae", "winkler", "coverage", "wilson", "diebold", "p_value", "dm_")
WORKFLOW = ROOT / ".github" / "workflows" / "shadow-088.yml"


def _tracked_text_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    return [
        p
        for p in out
        if p
        and p.endswith((".py", ".yml", ".yaml", ".md", ".json", ".txt", ".toml", ".gitignore"))
        and not p.startswith(("data/", "reports/"))
    ]


def test_only_the_registered_files_name_the_record() -> None:
    found = set()
    for p in _tracked_text_files():
        path = ROOT / p
        if path.is_file() and NAMES.search(path.read_text(encoding="utf-8", errors="ignore")):
            found.add(p)
    assert found <= ALLOWED, sorted(found - ALLOWED)


def test_no_module_imports_the_writer_except_its_own_tests() -> None:
    importers = []
    for p in _tracked_text_files():
        if not p.endswith(".py") or p in ("ml/shadow_088.py", "tests/test_shadow_088.py"):
            continue
        tree = ast.parse((ROOT / p).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "")] + [f"{node.module}.{a.name}" for a in node.names]
            if any(
                n.endswith(("shadow_088", "experiment_family_088", "experiment_family_088b"))
                for n in names
            ):
                importers.append(p)
    assert set(importers) <= {
        "scripts/analysis_silver_088.py",
        "scripts/adr088_look_run.py",
        "tests/test_adr088_look_run.py",
        "ml/silver_live.py",
        "scripts/apply_adr088_look.py",
        "tests/test_silver_live.py",
        "ml/experiment_family_088b.py",
        "scripts/analysis_silver_088b.py",
    }, importers


def test_the_live_path_never_opens_the_record() -> None:
    for rel in ("ml/silver_live.py", "scripts/apply_adr088_look.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for name in ("adr088_shadow", "sh.RECORD", "load_record", "DATA_ENC_KEY"):
            assert name not in src, (rel, name)


def test_the_writer_defines_no_scoring_function() -> None:
    tree = ast.parse((ROOT / "ml" / "shadow_088.py").read_text(encoding="utf-8"))
    bad = [
        n.name
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and any(w in n.name.lower() for w in SCORING_WORDS)
    ]
    assert not bad, bad


def test_the_writer_never_touches_the_live_forecast_or_the_page() -> None:
    src = (ROOT / "ml" / "shadow_088.py").read_text(encoding="utf-8")
    for live in (
        "forecast.json",
        "prices.json",
        "next_fix",
        "silver_rate",
        "silver_history",
        "silver.js",
    ):
        assert live not in src, live


def test_the_backtest_never_opens_the_record() -> None:
    for script in ("analysis_silver_088.py", "analysis_silver_088b.py"):
        src = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        for name in ("adr088_shadow", "sh.RECORD", "load_record", "DATA_ENC_KEY", "ibja_silver"):
            assert name not in src, (script, name)


def test_the_workflow_writes_only_the_data_branch_and_never_master_or_a_pull_request() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf.get(True) or wf.get("on")
    assert set(on) == {"schedule", "workflow_dispatch"}  # no push or pull_request trigger
    assert on["schedule"] == [{"cron": "40 13 * * 1-5"}]
    assert wf["permissions"] == {"contents": "read"}
    for forbidden in (
        "git push",
        "git commit",
        "gh pr ",
        "create-pull-request",
        "bot-pr-sync",
        "pull-requests: write",
        "git add",
        "refs/heads/master",
        "refs/heads/main",
    ):
        assert forbidden not in text, forbidden
    pushes = [
        s["run"]
        for job in wf["jobs"].values()
        for s in job["steps"]
        if "shadow_data_branch.py put" in str(s.get("run", ""))
    ]
    assert len(pushes) == 1
    (put_line,) = [ln for ln in pushes[0].splitlines() if "shadow_data_branch.py put" in ln]
    stored = [t for t in shlex.split(put_line) if t.endswith((".enc", ".sha256.json"))]
    assert len(stored) == 2 and all(t.startswith("data/encrypted/") for t in stored), stored
    assert "data/adr088_shadow.json" not in shlex.split(put_line)  # never the plaintext
    job = wf["jobs"]["shadow"]
    assert job["permissions"] == {"contents": "write"}
    assert wf["concurrency"] == {"group": "shadow-088", "cancel-in-progress": False}
    runs = " ".join(str(s.get("run", "")) for s in job["steps"])
    assert "python -m ml.shadow_088" in runs
