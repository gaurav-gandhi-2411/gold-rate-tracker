"""The ADR 076 look workflow must never publish decrypted data (the repo is public) and must run the
script with its pre-registered defaults (no option overrides)."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "adr076-look.yml"


def _text() -> str:
    return WF.read_text(encoding="utf-8")


def test_it_runs_on_dispatch_and_one_daily_cron_and_uploads_nothing() -> None:
    # 2026-11-29: scheduled as well, so a person's dispatch is not needed (the 11-23 look sat two days
    # undispatched). The look day depends on counts alone and a re-run returns the same answer.
    t = _text()
    wf = yaml.safe_load(t)
    on = wf.get("on", wf.get(True))
    assert set(on) == {"workflow_dispatch", "schedule"}, set(on)
    assert len(on["schedule"]) == 1 and re.fullmatch(r"\d+ \d+ \* \* \*", on["schedule"][0]["cron"])
    assert wf["permissions"] == {"contents": "read"}  # workflow level stays read-only
    # the one write is job-level, for the ops-log branch only (scripts/ops_log.py), nothing else
    assert wf["jobs"]["look"]["permissions"] == {"contents": "write"}
    assert t.count("contents: write") == 1
    for forbidden in ("upload-artifact", "git push", "git commit", "gh pr", "ntfy", "NTFY"):
        assert forbidden not in t, forbidden


def test_a_scheduled_run_stops_before_decrypting_once_every_look_is_announced() -> None:
    wf = yaml.safe_load(_text())
    steps = wf["jobs"]["look"]["steps"]
    names = [s["name"] for s in steps]
    done_at = next(i for i, n in enumerate(names) if n.startswith("Everything announced"))
    assert (
        "--check-done" in steps[done_at]["run"]
        and 'GITHUB_EVENT_NAME}" = "schedule"' in steps[done_at]["run"]
    )
    report = steps.pop()  # says which steps failed; reads their outcomes, no data and no key
    assert report["id"] == "nonblocking_report" and "DATA_ENC_KEY" not in str(report)
    for s in steps[done_at + 1 :]:
        assert s["if"] == "steps.done.outputs.skip != 'true'", s["name"]
    ann = steps[-1]
    assert ann["continue-on-error"] is True and "dated_look_record.py --adr 076" in ann["run"]


def test_it_runs_the_look_with_the_registered_defaults_and_prints_aggregates_only() -> None:
    t = _text()
    assert "uses: ./.github/actions/decrypt-data" in t and "secrets.DATA_ENC_KEY" in t
    cmd = re.search(r"run: (python scripts/check_adr066_promotion\.py[^\n]*)", t)
    assert cmd, "the check command is missing"
    flags = re.findall(r"--[a-z-]+", cmd.group(1))
    assert flags == ["--adr", "--out-dir"], flags  # no --min-fixes/--beta/... overrides
    assert "--adr 076" in cmd.group(1)
    assert '--out-dir "${RUNNER_TEMP}/adr076_report"' in t
    assert not re.search(r"\b(cat|head|tail|print)\b[^\n]*data/", t)
    assert "echo" not in t.replace("# ", "")
