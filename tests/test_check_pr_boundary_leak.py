"""Tests for scripts/check_pr_boundary_leak.py (X2/Z1, audit 2026-09-05)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check_pr_boundary_leak.py"
_spec = importlib.util.spec_from_file_location("check_pr_boundary_leak", _SCRIPT_PATH)
assert _spec is not None and _spec.loader is not None
mod = importlib.util.module_from_spec(_spec)
sys.modules["check_pr_boundary_leak"] = mod
_spec.loader.exec_module(mod)


def _proc(returncode=0, stdout="", stderr=""):
    class _Result:
        pass

    r = _Result()
    r.returncode = returncode
    r.stdout = stdout
    r.stderr = stderr
    return r


# ---------------------------------------------------------------------------
# _gh_json / _git -- fail closed on any subprocess failure
# ---------------------------------------------------------------------------


def test_gh_json_raises_on_nonzero_exit():
    with (
        patch("subprocess.run", return_value=_proc(returncode=1, stderr="not found")),
        pytest.raises(mod.BoundaryLeakError, match="failed"),
    ):
        mod._gh_json(["pr", "view", "999"])


def test_gh_json_raises_on_unparseable_output():
    with (
        patch("subprocess.run", return_value=_proc(returncode=0, stdout="not json")),
        pytest.raises(mod.BoundaryLeakError, match="unparseable"),
    ):
        mod._gh_json(["pr", "view", "999"])


_G504 = "HTTP 504: 504 Gateway Timeout (https://api.github.com/graphql)"


def test_gh_json_retries_a_gateway_timeout_and_returns_the_answer():
    seq = [_proc(1, stderr=_G504), _proc(1, stderr=_G504), _proc(0, stdout='[{"number": 7}]')]
    pauses: list[float] = []
    with patch("subprocess.run", side_effect=seq) as run:
        assert mod._gh_json(["pr", "list"], sleep=pauses.append) == [{"number": 7}]
    assert run.call_count == 3 and pauses == [5.0, 10.0]


def test_gh_json_still_fails_closed_after_the_last_transient_failure():
    with (
        patch("subprocess.run", return_value=_proc(1, stderr=_G504)) as run,
        pytest.raises(mod.BoundaryLeakError, match="504"),
    ):
        mod._gh_json(["pr", "list"], sleep=lambda s: None)
    assert run.call_count == mod.GH_ATTEMPTS  # bounded: never loops


def test_gh_json_does_not_retry_a_non_transient_failure():
    for stderr in ("HTTP 404: Not Found", "HTTP 401: Bad credentials", "unknown flag"):
        with (
            patch("subprocess.run", return_value=_proc(1, stderr=stderr)) as run,
            pytest.raises(mod.BoundaryLeakError),
        ):
            mod._gh_json(["pr", "list"], sleep=lambda s: pytest.fail("slept"))
        assert run.call_count == 1, stderr


def test_a_transient_failure_followed_by_unparseable_output_is_still_an_error():
    seq = [_proc(1, stderr=_G504), _proc(0, stdout="<html>")]
    with (
        patch("subprocess.run", side_effect=seq),
        pytest.raises(mod.BoundaryLeakError, match="unparseable"),
    ):
        mod._gh_json(["pr", "list"], sleep=lambda s: None)


def test_git_raises_on_nonzero_exit():
    with (
        patch("subprocess.run", return_value=_proc(returncode=128, stderr="bad ref")),
        pytest.raises(mod.BoundaryLeakError, match="failed"),
    ):
        mod._git(["rev-parse", "bogus"])


# ---------------------------------------------------------------------------
# check_foreign_commits -- Z1's replacement for the ancestry check
# ---------------------------------------------------------------------------


def test_foreign_commits_no_match_passes():
    """This PR's commits share no patch-id with any other open PR's commits."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/something"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"] and "head100" in args[2]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "log"] and "head200" in args[2]:
            return _proc(returncode=0, stdout="commitB\n")
        if args[:2] == ["git", "show"] and args[2] == "commitA":
            return _proc(returncode=0, stdout="diff for commitA")
        if args[:2] == ["git", "show"] and args[2] == "commitB":
            return _proc(returncode=0, stdout="diff for commitB")
        if args[:2] == ["git", "patch-id"]:
            # distinguish by which diff was piped in via kwargs["input"]
            inp = kwargs.get("input", "")
            if "commitA" in inp:
                return _proc(returncode=0, stdout="pidA fullshaA\n")
            return _proc(returncode=0, stdout="pidB fullshaB\n")
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [{"number": 200, "baseRefName": "master", "headRefOid": "head200"}]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert errors == []


def test_foreign_commits_shared_patch_id_fails():
    """The exact leak case: this PR's own commit shares patch content with a
    commit on another currently open PR -- must fail regardless of any label."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/something"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="leakedcommit\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="identical diff content")
        if args[:2] == ["git", "patch-id"]:
            # same patch-id regardless of which commit -- simulates identical content
            return _proc(returncode=0, stdout="sharedpid abcdefabcdef\n")
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [{"number": 406, "baseRefName": "master", "headRefOid": "head406"}]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert len(errors) == 1
    assert "#406" in errors[0]


def test_foreign_commits_no_unique_commits_passes():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/something"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert errors == []


def test_foreign_commits_skips_self_in_other_pr_list():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/something"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="diff")
        if args[:2] == ["git", "patch-id"]:
            return _proc(returncode=0, stdout="pid sha\n")
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:2] == ["gh", "pr"] and "list" in args:
            # only "other" PR in the list is this same PR -- must not compare against self
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [{"number": 100, "baseRefName": "master", "headRefOid": "head100"}]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert errors == []


def test_foreign_commits_empty_patch_id_not_an_error():
    """A commit with no patch content of its own (e.g. an empty merge commit)
    must be skipped, not crash the check."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/something"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="emptymerge\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="")
        if args[:2] == ["git", "patch-id"]:
            return _proc(returncode=0, stdout="")  # empty -- no patch content
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert errors == []


def test_foreign_commits_finds_leak_from_closed_source_pr():
    """AA2a: a leak whose source PR has since been CLOSED (not open) must
    still be caught -- the exact residual named in the module docstring."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/target"}),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="leakedcommit\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="identical diff content")
        if args[:2] == ["git", "patch-id"]:
            return _proc(returncode=0, stdout="sharedpid abcdefabcdef\n")
        if args[:3] == ["gh", "pr", "list"] and "open" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "number": 999,
                            "baseRefName": "master",
                            "headRefOid": "head999",
                            "headRefName": "fix/source-now-closed",
                        }
                    ]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert len(errors) == 1
    assert "#999" in errors[0]


def test_foreign_commits_skips_closed_pr_scan_for_bot_branch():
    """AA2a: a bot-pr-sync `bot/`-branch PR under test must not trigger the
    closed-PR comparison at all -- those PRs can neither source nor receive
    this leak, and the scan is the expensive part."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    {
                        "headRefOid": "head100",
                        "headRefName": "bot/data-sync",
                        "isCrossRepository": False,
                    }
                ),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="diff")
        if args[:2] == ["git", "patch-id"]:
            return _proc(returncode=0, stdout="pid sha\n")
        if args[:3] == ["gh", "pr", "list"] and "open" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            raise AssertionError("closed-PR scan must be skipped for a bot/ PR under test")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert errors == []


def test_recent_closed_prs_excludes_bot_branches_and_self():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "list"]:
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "number": 1,
                            "baseRefName": "master",
                            "headRefOid": "sha1",
                            "headRefName": "bot/data-sync",
                            "isCrossRepository": False,
                        },
                        {
                            "number": 2,
                            "baseRefName": "master",
                            "headRefOid": "sha2",
                            "headRefName": "fix/real-work",
                        },
                        {
                            "number": 100,
                            "baseRefName": "master",
                            "headRefOid": "sha100",
                            "headRefName": "fix/self",
                        },
                    ]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        result = mod._recent_closed_prs("owner/repo", exclude_pr=100)
    assert [p["number"] for p in result] == [2]


def test_recent_closed_prs_excludes_scratch_branches():
    """AG2 (audit 2026-09-11): scratch/-prefixed closed PRs are deliberate,
    disposable audit-proof reconstructions (this repo's own established
    convention, AA2a's #1526-#1530 and AF1b's #1561-#1563) -- comparing
    against them produces a direction-blind false positive whenever the PR
    under test is the ORIGINAL a scratch branch was built from, since a
    commit copied INTO a scratch PR reads identically (same patch-id) to
    one copied FROM it."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "list"]:
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "number": 1561,
                            "baseRefName": "fix/wire-calibration",
                            "headRefOid": "shaA",
                            "headRefName": "scratch/reconstruct-1539",
                        },
                        {
                            "number": 2,
                            "baseRefName": "master",
                            "headRefOid": "sha2",
                            "headRefName": "fix/real-work",
                        },
                        {
                            "number": 100,
                            "baseRefName": "master",
                            "headRefOid": "sha100",
                            "headRefName": "fix/self",
                        },
                    ]
                ),
            )
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        result = mod._recent_closed_prs("owner/repo", exclude_pr=100)
    assert [p["number"] for p in result] == [2]


# ---------------------------------------------------------------------------
# check_file_level_residue
# ---------------------------------------------------------------------------


def test_file_level_residue_all_files_explained_passes():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(returncode=0, stdout=json.dumps({"headRefOid": "head100"}))
        if args[:3] == ["gh", "pr", "diff"]:
            return _proc(returncode=0, stdout="a.py\nb.py\n")
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="a.py\nb.py\n")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_file_level_residue(100, "owner/repo", "master")
    assert errors == []


def test_file_level_residue_unexplained_file_fails():
    """A file in the full diff that no unique commit's own diff explains --
    e.g. hidden inside a merge commit's combined-diff view."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(returncode=0, stdout=json.dumps({"headRefOid": "head100"}))
        if args[:3] == ["gh", "pr", "diff"]:
            return _proc(returncode=0, stdout="a.py\nsneaked_in.py\n")
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="a.py\n")  # does not mention sneaked_in.py
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_file_level_residue(100, "owner/repo", "master")
    assert len(errors) == 1
    assert "sneaked_in.py" in errors[0]


def test_file_level_residue_no_commits_but_files_changed_fails():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(returncode=0, stdout=json.dumps({"headRefOid": "head100"}))
        if args[:3] == ["gh", "pr", "diff"]:
            return _proc(returncode=0, stdout="a.py\n")
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_file_level_residue(100, "owner/repo", "master")
    assert len(errors) == 1


def test_file_level_residue_no_commits_no_files_passes():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"]:
            return _proc(returncode=0, stdout=json.dumps({"headRefOid": "head100"}))
        if args[:3] == ["gh", "pr", "diff"]:
            return _proc(returncode=0, stdout="")
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_file_level_residue(100, "owner/repo", "master")
    assert errors == []


# ---------------------------------------------------------------------------
# check_boundary_overlap
# ---------------------------------------------------------------------------


def test_boundary_overlap_detects_shared_file():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "100":
            return _proc(returncode=0, stdout="worker-deadman/src/deadman.mjs\nREADME.md\n")
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "200":
            return _proc(returncode=0, stdout="worker-deadman/src/deadman.mjs\n")
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(returncode=0, stdout=json.dumps([{"number": 200}]))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_boundary_overlap(100, "owner/repo")
    assert len(errors) == 1
    assert "#200" in errors[0]
    assert "deadman.mjs" in errors[0]


def test_boundary_overlap_no_shared_files_passes():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "100":
            return _proc(returncode=0, stdout="README.md\n")
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "200":
            return _proc(returncode=0, stdout="ml/metrics.py\n")
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(returncode=0, stdout=json.dumps([{"number": 200}]))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_boundary_overlap(100, "owner/repo")
    assert errors == []


def test_boundary_overlap_skips_self():
    """A boundary-gated PR checking itself must not flag against its own files."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "100":
            return _proc(returncode=0, stdout="README.md\n")
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(returncode=0, stdout=json.dumps([{"number": 100}]))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_boundary_overlap(100, "owner/repo")
    assert errors == []


def test_boundary_overlap_no_other_gated_prs_passes():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "100":
            return _proc(returncode=0, stdout="README.md\n")
        if args[:2] == ["gh", "pr"] and "list" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        errors = mod.check_boundary_overlap(100, "owner/repo")
    assert errors == []


def test_boundary_overlap_fails_closed_on_diff_failure():
    """A gh call failing mid-check must raise, never be treated as 'no files'."""

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "diff"] and args[3] == "100":
            return _proc(returncode=1, stderr="rate limited")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run), pytest.raises(mod.BoundaryLeakError):
        mod.check_boundary_overlap(100, "owner/repo")


# ---------------------------------------------------------------------------
# Deleted base branch on a closed stacked PR (2026-09-23: #1916's base was
# deleted when #1892 merged, which made this check fail for every PR).
# ---------------------------------------------------------------------------


def _deleted_base_fake_run(stacked_pid: str, fetch_stderr: str = "couldn't find remote ref"):
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps({"headRefOid": "head100", "headRefName": "fix/target"}),
            )
        if args[:2] == ["git", "fetch"] and "gone-base" in args:
            return _proc(returncode=128, stderr=f"fatal: {fetch_stderr} gone-base")
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="owncommit\n")
        if args[:3] == ["gh", "api", "repos/owner/repo/pulls/916/commits"]:
            return _proc(returncode=0, stdout="stackedcommit\n")
        if args[:2] == ["git", "show"] and "stackedcommit" in args:
            return _proc(returncode=0, stdout="stacked diff")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="own diff")
        if args[:2] == ["git", "patch-id"]:
            pid = stacked_pid if kwargs.get("input") == "stacked diff" else "ownpid"
            return _proc(returncode=0, stdout=f"{pid} deadbeef\n")
        if args[:3] == ["gh", "pr", "list"] and "open" in args:
            return _proc(returncode=0, stdout=json.dumps([]))
        if args[:3] == ["gh", "pr", "list"] and "closed" in args:
            closed = [
                {
                    "number": 916,
                    "baseRefName": "gone-base",
                    "headRefOid": "head916",
                    "headRefName": "feat/stacked",
                }
            ]
            return _proc(returncode=0, stdout=json.dumps(closed))
        raise AssertionError(f"unexpected call: {args}")

    return fake_run


def test_deleted_base_on_closed_pr_falls_back_and_passes_when_clean():
    with patch("subprocess.run", side_effect=_deleted_base_fake_run("otherpid")):
        assert mod.check_foreign_commits(100, "owner/repo", "master") == []


def test_deleted_base_fallback_still_detects_a_real_leak():
    with patch("subprocess.run", side_effect=_deleted_base_fake_run("ownpid")):
        errors = mod.check_foreign_commits(100, "owner/repo", "master")
    assert len(errors) == 1
    assert "#916" in errors[0]


def test_other_fetch_failures_still_fail_closed():
    fake = _deleted_base_fake_run("otherpid", fetch_stderr="Authentication failed for")
    with patch("subprocess.run", side_effect=fake), pytest.raises(mod.BoundaryLeakError):
        mod.check_foreign_commits(100, "owner/repo", "master")


def test_unique_commits_excludes_merge_commits():
    """A merge's `git show` is only its conflict-resolution hunks; two PRs that
    resolved the same generated-file conflict identically matched as a false
    foreign commit (#1933 vs #1921). Merges must not be patch-id'd."""
    seen: list[list[str]] = []

    def fake_run(args, **kwargs):
        seen.append(list(args))
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="c1\nc2\n")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        assert mod._unique_commits("master", "head") == ["c1", "c2"]
    log_calls = [a for a in seen if a[:2] == ["git", "log"]]
    assert log_calls and "--no-merges" in log_calls[0]


def test_api_commit_list_keeps_single_parent_commits_only():
    seen: list[list[str]] = []

    def fake_run(args, **kwargs):
        seen.append(list(args))
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["gh", "api"]:
            return _proc(returncode=0, stdout="c1\n")
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        assert mod._pr_commits_via_api(916, "owner/repo") == ["c1"]
    api_call = next(a for a in seen if a[:2] == ["gh", "api"])
    assert "select((.parents | length) == 1)" in api_call[api_call.index("--jq") + 1]


# --- 2026-11-03: a fork PR named bot/<x> gets no bot exemption ---------------------------------------------


@pytest.mark.parametrize("cross", [{"isCrossRepository": True}, {"isCrossRepository": None}, {}])
def test_a_fork_pr_named_like_a_bot_branch_still_gets_the_closed_pr_scan(cross):
    """A fork, or a response without an explicit `false`, never earns the bot exemption."""
    calls = []

    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "view"] and args[3] == "100":
            return _proc(
                returncode=0,
                stdout=json.dumps(
                    {"headRefOid": "head100", "headRefName": "bot/data-sync", **cross}
                ),
            )
        if args[:2] == ["git", "fetch"]:
            return _proc(returncode=0)
        if args[:2] == ["git", "log"]:
            return _proc(returncode=0, stdout="commitA\n")
        if args[:2] == ["git", "show"]:
            return _proc(returncode=0, stdout="diff")
        if args[:2] == ["git", "patch-id"]:
            return _proc(returncode=0, stdout="pid sha\n")
        if args[:3] == ["gh", "pr", "list"]:
            calls.append("closed" if "closed" in args else "open")
            return _proc(returncode=0, stdout=json.dumps([]))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        mod.check_foreign_commits(100, "owner/repo", "master")
    assert "closed" in calls


def test_a_closed_fork_pr_named_like_a_bot_branch_is_still_compared():
    def fake_run(args, **kwargs):
        if args[:3] == ["gh", "pr", "list"]:
            rows = [
                {
                    "number": 1,
                    "baseRefName": "master",
                    "headRefOid": "s1",
                    "headRefName": "bot/data-sync",
                    "isCrossRepository": True,
                },
                {
                    "number": 3,
                    "baseRefName": "master",
                    "headRefOid": "s3",
                    "headRefName": "bot/og-image",
                },  # flag missing: not ours either
            ]
            return _proc(returncode=0, stdout=json.dumps(rows))
        raise AssertionError(f"unexpected call: {args}")

    with patch("subprocess.run", side_effect=fake_run):
        result = mod._recent_closed_prs("owner/repo", exclude_pr=100)
    assert [p["number"] for p in result] == [1, 3]
