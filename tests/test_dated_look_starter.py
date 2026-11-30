"""check-price.yml starts the dated look and read workflows when GitHub's cron skipped them."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
STEP = "Start the dated look and read workflows if they have not run today"


def _step() -> str:
    text = (WF / "check-price.yml").read_text(encoding="utf-8")
    parts = text.split("      - name: ")
    mine = [p for p in parts if p.startswith(STEP)]
    assert len(mine) == 1
    return mine[0]


def test_the_starter_never_fails_the_run_and_runs_even_after_a_failure() -> None:
    s = _step()
    assert "continue-on-error: true" in s and "if: always()" in s


def test_it_starts_each_workflow_only_after_its_slot_and_in_dependency_order() -> None:
    s = _step()
    calls = re.findall(r"^\s+start_dated (\S+) (\d{4})$", s, re.M)
    assert calls == [
        ("adr076-look.yml", "0750"),
        ("adr077-look.yml", "0820"),
        ("w2-read.yml", "0850"),
    ]
    for wf, after in calls:
        cron = re.search(r'cron: "(\d+) (\d+) \* \* \*"', (WF / wf).read_text(encoding="utf-8"))
        assert cron, wf
        slot = int(cron.group(2)) * 100 + int(cron.group(1))
        assert int(after) > slot, (wf, "the starter must trail the workflow's own cron slot")


def test_it_starts_nothing_when_a_run_exists_today_or_the_listing_failed() -> None:
    s = _step()
    assert 'select(.conclusion == "success" or .status != "completed")' in s
    assert 'if [ -z "$n" ]' in s and "not starting it" in s
    assert 'gh workflow run "${wf}" --ref master' in s


def test_every_started_workflow_is_a_dispatchable_workflow_with_its_own_daily_cron() -> None:
    for wf in ("adr076-look.yml", "adr077-look.yml", "w2-read.yml"):
        text = (WF / wf).read_text(encoding="utf-8")
        assert "workflow_dispatch:" in text and "schedule:" in text, wf
