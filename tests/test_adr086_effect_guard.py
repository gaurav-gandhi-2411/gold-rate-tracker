"""ADR 086 effect guard: the forward record is written and read by nobody before the success gate's read.

Same shape as tests/test_adr082_effect_guard.py and tests/test_adr085_effect_guard.py: an explicit list of everything
that may name the record, so a reader added later has to be added here by the PR that adds it, after the read rule."""

from __future__ import annotations

import ast
import re
import shlex
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
NAMES = re.compile(r"adr086_shadow|shadow_086|experiment_family_086")
# Everything that may mention the record, its writer or its frozen rule.
ALLOWED = {
    "ml/shadow_086.py",
    "ml/experiment_family_086.py",
    "tests/test_shadow_086.py",
    "tests/test_adr086_experiment_family.py",
    "tests/test_adr086_effect_guard.py",
    "tests/test_adr080_experiment_family.py",  # its inert-module allow-list names the writer
    "scripts/data_crypt.py",
    "scripts/shadow_data_branch.py",  # copies the record's ciphertext to and from its branch; reads nothing
    ".github/workflows/shadow-086.yml",
    ".gitignore",
    "docs/adr/086-shop-price-estimate-when-the-laptop-is-off.md",
    "docs/AUTONOMY_LOG.md",
    "docs/FOR_GG.md",
}
# Words that mean "compute an effect or a score": none may appear as a function name in the writer.
SCORING_WORDS = ("score", "mae", "winkler", "coverage", "wilson", "diebold", "p_value", "dm_")
WORKFLOW = ROOT / ".github" / "workflows" / "shadow-086.yml"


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
        if not p.endswith(".py") or p in ("ml/shadow_086.py", "tests/test_shadow_086.py"):
            continue
        tree = ast.parse((ROOT / p).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [(node.module or "")] + [f"{node.module}.{a.name}" for a in node.names]
            if any(n.endswith(("shadow_086", "experiment_family_086")) for n in names):
                importers.append(p)
    assert set(importers) <= {"tests/test_adr086_experiment_family.py"}, importers


def test_the_writer_defines_no_scoring_function() -> None:
    for rel in ("ml/shadow_086.py", "ml/experiment_family_086.py"):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        bad = [
            n.name
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and any(w in n.name.lower() for w in SCORING_WORDS)
        ]
        assert not bad, (rel, bad)


def test_the_writer_never_touches_the_live_forecast_or_the_page() -> None:
    """It reads the reading history and the IBJA file as inputs; it never names the live outputs."""
    src = (ROOT / "ml" / "shadow_086.py").read_text(encoding="utf-8")
    for live in ("forecast.json", "next_fix", "calibration.json", "app.js"):
        assert live not in src, live


def test_the_writer_does_not_use_the_hourly_models_effect_code_or_records() -> None:
    """The 0.5 pass-through is implemented here; nothing of the hourly model's scorer or log is read."""
    for rel in ("ml/shadow_086.py", "ml/experiment_family_086.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for (
            banned
        ) in (  # spelled in halves so this test file itself is not a use (ADR 076/077 guards)
            "nextfix_" + "intraday",
            "hourly_" + "beta05",
            "afternoon_" + "slot",
            "beta_" + "0.5",
            "hourly_" + "b05",
            "_cluster_" + "ci",
        ):
            assert banned not in src, (rel, banned)


def test_the_writer_imports_nothing_that_scores_or_reads_a_live_model() -> None:
    """Its only first-party imports are the IBJA fix loader, the rule, the leak guard, the atomic writer and the
    macro bar fetch (network function)."""
    tree = ast.parse((ROOT / "ml" / "shadow_086.py").read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            if parts == ["ml"]:
                mods |= {a.name for a in node.names}
            elif parts[0] == "ml":
                mods.add(parts[1])
    assert mods == {"nextfix", "experiment_family_086", "leak_guard", "demotion", "macro"}, mods


def test_the_workflow_writes_only_the_data_branch_and_never_master_or_a_pull_request() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf.get(True) or wf.get("on")
    assert set(on) == {"schedule", "workflow_dispatch"}  # no push or pull_request trigger
    assert on["schedule"] == [{"cron": "50 */2 * * *"}]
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
    job = wf["jobs"]["shadow"]
    puts = [s["run"] for s in job["steps"] if "shadow_data_branch.py put" in str(s.get("run", ""))]
    assert len(puts) == 2  # one independent put per record, each with its own status file
    plaintext = {"data/adr086_shadow.json", "data/adr062_kalman_shadow.json"}
    statuses = []
    for run in puts:
        (put_line,) = [ln for ln in run.splitlines() if "shadow_data_branch.py put" in ln]
        tokens = shlex.split(put_line)
        stored = [t for t in tokens if t.endswith((".enc", ".sha256.json"))]
        assert len(stored) == 2 and all(t.startswith("data/encrypted/") for t in stored), stored
        assert not plaintext & set(tokens)  # never the plaintext
        statuses.append(tokens[tokens.index("--status-file") + 1])
    assert len(set(statuses)) == 2
    assert job["permissions"] == {"contents": "write"}
    assert wf["concurrency"] == {"group": "shadow-086", "cancel-in-progress": False}
    runs = " ".join(str(s.get("run", "")) for s in job["steps"])
    assert "python -m ml.shadow_086" in runs
    by_run = {str(s.get("run", "")): s for s in job["steps"]}
    (kalman,) = [s for r, s in by_run.items() if "run_kalman_shadow.py" in r]
    assert (
        kalman.get("continue-on-error") is True
    )  # the frozen ADR 062 script never blocks the 086 record
    (writer,) = [s for r, s in by_run.items() if "python -m ml.shadow_086" in r]
    assert "continue-on-error" not in writer
