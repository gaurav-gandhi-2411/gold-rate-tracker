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
        ("adr082-look.yml", "1740"),
        ("dependabot-lock-refresh.yml", "0930"),
    ]
    for wf, after in calls:
        if wf == "dependabot-lock-refresh.yml":
            continue  # a 2-hourly sweep, not a once-a-day slot: its own test below

        cron = re.search(r'cron: "(\d+) (\d+) \* \* \*"', (WF / wf).read_text(encoding="utf-8"))
        assert cron, wf
        slot = int(cron.group(2)) * 100 + int(cron.group(1))
        assert int(after) > slot, (wf, "the starter must trail the workflow's own cron slot")


def test_it_starts_nothing_when_a_run_exists_today_or_the_listing_failed() -> None:
    s = _step()
    assert 'select(.conclusion == "success" or .status != "completed")' in s
    assert 'if [ -z "$n" ]' in s and "not starting it" in s
    assert 'gh workflow run "${wf}" --ref master' in s


def test_the_weekly_ibja_store_counts_is_started_on_mondays_only_after_its_cron() -> None:
    # GG 2026-12-17: GitHub started its Monday cron 13-20 h late three Mondays running.
    s = _step()
    m = re.search(
        r'^\s+if \[ "\$\(date -u \+%u\)" = "1" \]; then start_dated ibja-store-counts\.yml (\d{4}); '
        r'else echo "ibja-store-counts\.yml: not due \(Mondays only\)"; fi$',
        s,
        re.M,
    )
    assert m, "the Monday-only start of ibja-store-counts.yml is missing or changed"
    text = (WF / "ibja-store-counts.yml").read_text(encoding="utf-8")
    cron = re.search(r'cron: "(\d+) (\d+) \* \* 1"', text)  # Mondays
    assert cron and "workflow_dispatch:" in text
    assert int(m.group(1)) > int(cron.group(2)) * 100 + int(cron.group(1))
    # read only: an extra start can change nothing
    assert "contents: read" in text and "git push" not in text


def test_every_started_workflow_is_a_dispatchable_workflow_with_its_own_daily_cron() -> None:
    for wf in ("adr076-look.yml", "adr077-look.yml", "w2-read.yml", "adr082-look.yml"):
        text = (WF / wf).read_text(encoding="utf-8")
        assert "workflow_dispatch:" in text and "schedule:" in text, wf


def test_the_lock_refresh_sweep_is_started_daily_after_its_first_cron_of_the_day() -> None:
    # GG 2026-12-19: the sweep replaces pull_request_target; the starter covers skipped crons.
    text = (WF / "dependabot-lock-refresh.yml").read_text(encoding="utf-8")
    cron = re.search(r'cron: "(\d+) \*/(\d+) \* \* \*"', text)
    assert cron and "workflow_dispatch:" in text
    s = _step()
    after = re.search(r"^\s+start_dated dependabot-lock-refresh\.yml (\d{4})$", s, re.M)
    first_slot = 0 * 100 + int(cron.group(1))  # */N hours starts at hour 00, so HHMM = 00MM
    assert after and int(after.group(1)) > first_slot
    # its dispatch input is optional, so the starter's bare `gh workflow run` sweeps every PR
    assert "required: false" in text
