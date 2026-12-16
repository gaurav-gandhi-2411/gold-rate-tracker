"""scripts/clean_day.py: the one definition of a clean day. No network, no ambient clock."""

from __future__ import annotations

import io
import json
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import clean_day as cd

D = date(2026, 12, 1)
NOW = datetime(2026, 12, 3, 6, 0, tzinfo=UTC)


def _t(day: int, hh: int, mm: int = 0) -> datetime:
    """``day`` is the December day number; 0 is 30 Nov and -1 is 29 Nov."""
    return datetime(2026, 12, 1, hh, mm, tzinfo=UTC) + timedelta(days=day - 1)


def _every_3h(first_day: int = 0) -> list[tuple[datetime, bool]]:
    out, t = [], _t(first_day, 0)
    while t < _t(3, 0):
        out.append((t, True))
        t += timedelta(hours=3)
    return out


def _facts(**kw) -> cd.Facts:
    base = {
        "forecasts": _every_3h(),
        "runs": [(_t(1, 3), "success")],
        "data_prs": [],
        "master_checks": [],
    }
    base.update(kw)
    return cd.Facts(**base)


def test_the_thresholds_are_the_ones_the_plan_and_live_freshness_state() -> None:
    import live_freshness

    assert cd.FORECAST_LIMIT_H == live_freshness.LIMITS_H["forecast"] == 9.0
    assert cd.DATA_PR_LIMIT_H == 2.0 and cd.DAYS_NEEDED == 14
    plan = (ROOT / "docs" / "CLOSEOUT_PLAN.md").read_text(encoding="utf-8")
    assert "scripts/clean_day.py" in plan and "9 h" in plan and "2 h" in plan


def test_a_normal_day_is_clean() -> None:
    assert cd.evaluate(D, _facts(), NOW).state == "clean"


def test_a_forecast_gap_over_9_hours_inside_the_day_is_not_clean() -> None:
    fc = [(t, a) for t, a in _every_3h() if not (_t(1, 3) <= t <= _t(1, 12))]
    r = cd.evaluate(D, _facts(forecasts=fc), NOW)
    assert r.state == "not clean" and any(x.startswith("C1") for x in r.reasons)


def test_a_gap_of_exactly_9_hours_is_still_clean_and_just_over_is_not() -> None:
    ok = [(_t(0, 0), True), (_t(1, 0), True), (_t(1, 9), True), (_t(1, 18), True), (_t(2, 2), True)]
    assert cd.evaluate(D, _facts(forecasts=ok), NOW).state == "clean"
    bad = [
        (_t(0, 0), True),
        (_t(1, 0), True),
        (_t(1, 9, 1), True),
        (_t(1, 12), True),
        (_t(2, 0), True),
    ]
    assert cd.evaluate(D, _facts(forecasts=bad), NOW).state == "not clean"


def test_an_outage_is_charged_to_the_days_in_which_the_age_passed_the_limit() -> None:
    # last forecast 18:00 on the 1st, next 06:00 on the 2nd: 6 h old at the end of the 1st (clean),
    # 12 h old when the next one lands on the 2nd (not clean)
    fc = [(t, a) for t, a in _every_3h() if not (_t(1, 18) < t < _t(2, 6))]
    assert cd.evaluate(D, _facts(forecasts=fc), NOW).state == "clean"
    assert cd.evaluate(date(2026, 12, 2), _facts(forecasts=fc), NOW).state == "not clean"
    # a longer one (last at 12:00 on the 1st, next at 12:00 on the 2nd) spoils both days
    fc2 = [(t, a) for t, a in _every_3h() if not (_t(1, 12) < t < _t(2, 12))]
    assert cd.evaluate(D, _facts(forecasts=fc2), NOW).state == "not clean"
    assert cd.evaluate(date(2026, 12, 2), _facts(forecasts=fc2), NOW).state == "not clean"


def test_the_last_forecast_is_judged_up_to_the_end_of_the_day() -> None:
    fc = [(t, a) for t, a in _every_3h() if t <= _t(1, 12)] + [(_t(2, 3), True)]
    assert cd.evaluate(D, _facts(forecasts=fc), NOW).state == "not clean"


def test_a_paused_model_is_not_clean() -> None:
    fc = [(t, t != _t(1, 9)) for t, _ in _every_3h()]
    r = cd.evaluate(D, _facts(forecasts=fc), NOW)
    assert r.state == "not clean" and any(x.startswith("C2") for x in r.reasons)


def test_a_failed_check_price_run_is_not_clean_but_cancelled_is() -> None:
    r = cd.evaluate(D, _facts(runs=[(_t(1, 3), "success"), (_t(1, 6), "failure")]), NOW)
    assert r.state == "not clean" and any(x.startswith("C3") for x in r.reasons)
    assert cd.evaluate(D, _facts(runs=[(_t(1, 6), "cancelled")]), NOW).state == "clean"
    assert cd.evaluate(D, _facts(runs=[(_t(2, 6), "failure")]), NOW).state == "clean"


def test_a_data_pr_open_over_2_hours_is_not_clean() -> None:
    r = cd.evaluate(D, _facts(data_prs=[(_t(1, 9), _t(1, 11, 30))]), NOW)
    assert r.state == "not clean" and any(x.startswith("C4") for x in r.reasons)
    assert cd.evaluate(D, _facts(data_prs=[(_t(1, 9), _t(1, 10, 59))]), NOW).state == "clean"
    # a PR open across midnight counts for the later day too; one that ended before the day does not
    assert cd.evaluate(D, _facts(data_prs=[(_t(0, 9), _t(1, 1))]), NOW).state == "not clean"
    assert cd.evaluate(D, _facts(data_prs=[(_t(-1, 9), _t(0, 1))]), NOW).state == "clean"


def test_unreadable_sources_and_unfinished_days_are_unknown_never_clean() -> None:
    assert cd.evaluate(D, _facts(runs=None), NOW).state == "unknown"
    assert cd.evaluate(D, _facts(forecasts=None), NOW).state == "unknown"
    assert cd.evaluate(D, _facts(data_prs=None), NOW).state == "unknown"
    assert cd.evaluate(D, _facts(master_checks=None), NOW).state == "unknown"
    assert cd.evaluate(D, _facts(), _t(1, 20)).state == "unknown"


def test_no_forecast_in_the_lookback_window_is_not_clean() -> None:
    fc = [(t, a) for t, a in _every_3h() if t >= _t(1, 6)]
    r = cd.evaluate(D, _facts(forecasts=fc), NOW)
    assert r.state == "not clean"


def test_the_count_is_the_trailing_run_and_a_failed_day_restarts_it() -> None:
    def R(*states: str) -> list[cd.DayResult]:
        return [cd.DayResult(D + timedelta(days=i), s) for i, s in enumerate(states)]

    assert cd.count_from(R("clean", "clean", "clean")) == 3
    assert cd.count_from(R("clean", "not clean", "clean", "clean")) == 2
    assert cd.count_from(R("clean", "clean", "unknown")) == 0
    assert cd.count_from([]) == 0


def test_report_says_complete_only_at_14_clean_days() -> None:
    days = [cd.DayResult(D + timedelta(days=i), "clean") for i in range(14)]
    assert "COUNT COMPLETE" in cd.report(D, days)
    assert "COUNT COMPLETE" not in cd.report(D, days[:13])
    assert "13 of 14" in cd.report(D, days[:13])


def _gh(
    forecast_hours: list[datetime],
    runs: list[dict],
    prs: list[dict],
    master: dict[str, list[str]] | None = None,
    committed: dict[str, str] | None = None,
):
    shas = {f"sha{i}": t for i, t in enumerate(forecast_hours)}

    def gh(args: list[str]) -> str:
        if args[0] == "api" and "commits?sha=master" in args[1]:
            when = committed or {}
            return "\n".join(f"{s}\t{when.get(s, '2026-11-30T09:00:00Z')}" for s in master or {})
        if args[0] == "api" and "/check-runs" in args[1]:
            return "\n".join(master[args[1].split("/commits/")[1].split("/")[0]])
        if args[0] == "api" and "commits?path=data/forecast.json" in args[1]:
            return "\n".join(shas)
        if args[0] == "api":
            sha = args[-1].split("ref=")[1]
            return json.dumps({"predicted_at": shas[sha].isoformat(), "next_fix": {"active": True}})
        if args[:2] == ["run", "list"]:
            return json.dumps(runs)
        if args[:2] == ["pr", "list"]:
            return json.dumps(prs)
        raise AssertionError(args)

    return gh


def test_run_reads_the_sources_and_reports_without_failing(capsys) -> None:
    hours = [t for t, _ in _every_3h()]
    gh = _gh(
        hours,
        [{"createdAt": "2026-12-01T03:00:00Z", "conclusion": "success"}],
        [
            {
                "createdAt": "2026-12-01T09:00:00Z",
                "mergedAt": "2026-12-01T09:40:00Z",
                "closedAt": None,
                "isCrossRepository": False,
            },
            {  # a fork PR that only carries the branch name, open for days: not the repo's sync
                "createdAt": "2026-11-30T09:00:00Z",
                "mergedAt": None,
                "closedAt": None,
                "isCrossRepository": True,
            },
        ],
    )
    assert cd.run(D, NOW, "o/r", gh=gh) == 0
    out = capsys.readouterr().out
    assert "| 2026-12-01 | clean |" in out and "| 2026-12-02 | clean |" in out


def test_a_data_pr_row_that_does_not_say_where_it_comes_from_still_counts() -> None:
    hours = [t for t, _ in _every_3h()]
    pr = {"createdAt": "2026-12-01T09:00:00Z", "mergedAt": "2026-12-01T14:00:00Z", "closedAt": None}
    gh = _gh(hours, [], [pr])  # no isCrossRepository field: kept, so the 5 h PR spoils the day
    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh)
    assert len(facts.data_prs) == 1
    assert cd.evaluate(D, facts, NOW).state == "not clean"


def test_a_forecast_dated_in_the_future_cannot_hide_a_real_gap() -> None:
    # ages are measured between consecutive publications, so a predicted_at far ahead only adds an
    # interval that starts in the future; the real hole (09:00 -> 03:00 next day) is still charged
    real = [t for t, _ in _every_3h() if not (_t(1, 9) < t < _t(2, 3))]
    gh = _gh([*real, NOW + timedelta(days=30)], [], [])
    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh)
    assert cd.evaluate(D, facts, NOW).state == "not clean"


def test_c5_a_required_check_red_on_master_over_an_hour_is_not_clean() -> None:
    red = [(_t(1, 9), "lint", "failure"), (_t(1, 10, 30), "lint", "success")]
    r = cd.evaluate(D, _facts(master_checks=red), NOW)
    assert r.state == "not clean" and any(x.startswith("C5 lint") for x in r.reasons)
    ok = [(_t(1, 9), "lint", "failure"), (_t(1, 9, 59), "lint", "success")]
    assert cd.evaluate(D, _facts(master_checks=ok), NOW).state == "clean"


def test_c5_red_that_is_still_open_runs_to_now_and_spans_days() -> None:
    open_red = [(_t(1, 22), "pwa-js", "failure")]
    assert cd.evaluate(D, _facts(master_checks=open_red), NOW).state == "not clean"
    assert cd.evaluate(date(2026, 12, 2), _facts(master_checks=open_red), NOW).state == "not clean"
    before = [(_t(-1, 22), "pwa-js", "failure"), (_t(0, 1), "pwa-js", "success")]
    assert cd.evaluate(D, _facts(master_checks=before), NOW).state == "clean"


def test_c5_only_success_closes_a_red_and_a_cancel_does_not_open_one() -> None:
    cancelled = [(_t(1, 9), "lint", "failure"), (_t(1, 12), "lint", "cancelled")]
    assert cd.evaluate(D, _facts(master_checks=cancelled), NOW).state == "not clean"
    only_cancel = [(_t(1, 9), "lint", "cancelled"), (_t(1, 20), "lint", "skipped")]
    assert cd.evaluate(D, _facts(master_checks=only_cancel), NOW).state == "clean"


def test_c5_contexts_are_the_required_ones_and_each_is_tracked_alone() -> None:
    import check_required_checks_skippable as req

    assert list(cd.REQUIRED_CHECKS) == req.REQUIRED and cd.MASTER_RED_LIMIT_H == 1.0
    # lint green does not close pwa-js red
    mix = [(_t(1, 9), "pwa-js", "failure"), (_t(1, 10), "lint", "success")]
    assert cd.evaluate(D, _facts(master_checks=mix), NOW).state == "not clean"


def test_c5_is_read_from_master_commit_check_runs() -> None:
    hours = [t for t, _ in _every_3h()]
    runs = {
        "abc": ["lint\tfailure\t2026-12-01T09:00:00Z", "other\tfailure\t2026-12-01T09:00:00Z"],
        "def": ["lint\tsuccess\t2026-12-01T11:00:00Z"],
    }
    gh = _gh(hours, [], [], master=runs)
    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh)
    assert sorted(c for _, c, _ in facts.master_checks) == [
        "lint",
        "lint",
    ]  # "other" is not required
    assert cd.evaluate(D, facts, NOW).state == "not clean"


def test_c5_reads_every_master_commit_including_skip_ci_ones() -> None:
    # Skipping `[skip ci]` commits was disproved on 2026-12-17 (44 required check runs on them across
    # 703 commits), so the listing must not filter and every listed commit's check runs are read.
    seen: list[list[str]] = []
    hours = [t for t, _ in _every_3h()]
    master = {
        "abc": ["lint\tfailure\t2026-12-01T09:00:00Z"],
        "def": ["pwa-js\tsuccess\t2026-12-01T10:00:00Z"],
    }
    inner = _gh(hours, [], [], master=master)

    def gh(args: list[str]) -> str:
        seen.append(args)
        return inner(args)

    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh)
    listing = [a for a in seen if "commits?sha=master" in a[1]]
    assert len(listing) == 1
    jq = listing[0][listing[0].index("--jq") + 1]
    assert jq == ".[] | [.sha, .commit.committer.date] | @tsv"  # no filter
    assert sum("/check-runs" in a[1] for a in seen) == 2
    assert sorted(c for _, c, _ in facts.master_checks) == ["lint", "pwa-js"]


def _recording(inner):
    seen: list[list[str]] = []

    def gh(args: list[str]) -> str:
        seen.append(args)
        return inner(args)

    return gh, seen


def _cache_world():
    hours = [t for t, _ in _every_3h()]
    master = {
        "old": ["lint\tfailure\t2026-12-01T09:00:00Z"],
        "running": ["lint\tsuccess\t2026-12-01T09:00:00Z", "pwa-js\t\t"],  # one still going
        "new": ["pwa-js\tsuccess\t2026-12-02T23:00:00Z"],
    }
    when = {"new": "2026-12-02T22:00:00Z"}  # under CACHE_SETTLE_H before NOW
    return _gh(hours, [], [], master=master, committed=when)


def test_a_second_run_with_the_cache_reads_only_what_can_still_change_and_agrees(tmp_path) -> None:
    since = _t(1, 0) - timedelta(hours=48)
    gh1, seen1 = _recording(_cache_world())
    cache: dict = {}
    first = cd.read_facts("o/r", since, NOW, gh1, cache=cache)
    path = tmp_path / "cache.json"
    cd.save_cache(str(path), cache)
    gh2, seen2 = _recording(_cache_world())
    second = cd.read_facts("o/r", since, NOW, gh2, cache=cd.load_cache(str(path)))
    assert sorted(first.master_checks) == sorted(second.master_checks)
    assert first.forecasts == second.forecasts and not second.errors
    # settled: the old commit, and every forecast file. Read again: the running one and the new one.
    reread = sorted(
        a[1].split("/commits/")[1].split("/")[0] for a in seen2 if "/check-runs" in a[1]
    )
    assert reread == ["new", "running"]
    assert not [a for a in seen2 if "contents/" in a[-1]]
    assert sum("contents/" in a[-1] for a in seen1) == len(first.forecasts) > 0
    assert sorted(cache["checks"]) == ["old"]


def test_reads_that_succeeded_are_kept_when_another_read_fails() -> None:
    # A spent budget or a dead call fails the source for today, but must not throw away the reads
    # that landed, or a slow day would repeat every day and never finish.
    inner = _cache_world()

    def gh(args: list[str]) -> str:
        if "/commits/running/check-runs" in args[1] or "ref=sha5" in args[-1]:
            raise cd.BudgetExceededError("time budget of 170 s ran out")
        return inner(args)

    cache: dict = {}
    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh, cache=cache)
    assert facts.master_checks is None and facts.forecasts is None
    assert set(facts.errors) == {"master_checks", "forecasts"}
    assert sorted(cache["checks"]) == ["old"]
    assert len(cache["forecasts"]) == len([t for t, _ in _every_3h()]) - 1  # all but sha5


def test_one_failed_read_does_not_cancel_the_reads_not_yet_started(monkeypatch) -> None:
    # pool.map cancels queued reads once one raises; with one worker that would be every read after
    # the first. Deterministic, unlike the timing-dependent flake it pins (2026-12-17).
    monkeypatch.setattr(cd, "READ_WORKERS", 1)
    ran: list[str] = []

    def fn(x: str) -> str:
        ran.append(x)
        if x in ("a", "c"):
            raise RuntimeError(f"dead {x}")
        return x

    try:
        cd._pmap(fn, ["a", "b", "c", "d", "e"])
    except RuntimeError as exc:
        assert str(exc) == "dead a"  # the first error in input order
    else:
        raise AssertionError("an error must still be raised")
    assert sorted(ran) == ["a", "b", "c", "d", "e"]
    assert cd._pmap(str.upper, ["x", "y"]) == ["X", "Y"]


def test_a_missing_broken_or_old_version_cache_means_a_full_read(tmp_path) -> None:
    assert cd.load_cache("") == {}
    assert cd.load_cache(str(tmp_path / "absent.json")) == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert cd.load_cache(str(bad)) == {}
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 0, "checks": {"x": []}}), encoding="utf-8")
    assert cd.load_cache(str(old)) == {}
    v = cd.CACHE_VERSION
    for bad_entries in (
        {"checks": {"x": "lint\tfailure\t2026-12-01T09:00:00Z"}},  # a string, not a list
        {"checks": {"x": [1]}},
        {"forecasts": {"x": ["2026-12-01T00:00:00+00:00"]}},
    ):
        wrong = tmp_path / "wrong.json"
        wrong.write_text(json.dumps({"version": v, **bad_entries}), encoding="utf-8")
        assert cd.load_cache(str(wrong)) == {}, bad_entries
    good = {"forecasts": {"s": ["2026-12-01T00:00:00+00:00", True]}, "checks": {"c": ["a\tb\tc"]}}
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"version": v, **good}), encoding="utf-8")
    assert cd.load_cache(str(ok)) == good
    cd.save_cache(str(tmp_path / "no" / "dir.json"), {"checks": {}})  # unwritable: no raise


def test_an_unreadable_source_reason_is_one_line() -> None:
    assert cd._err(RuntimeError("gh: rate limit\nexceeded   for\tuser")) == (
        "gh: rate limit exceeded for user"
    )


def test_the_cache_is_saved_even_when_reading_raises_unexpectedly(tmp_path, monkeypatch) -> None:
    def boom(*_a, cache=None, **_k):
        cache.setdefault("checks", {})["landed"] = ["lint\tsuccess\t2026-12-01T09:00:00Z"]
        raise OSError("gh not found")

    monkeypatch.setattr(cd, "read_facts", boom)
    path = str(tmp_path / "c.json")
    with pytest.raises(OSError, match="gh not found"):
        cd.run(D, NOW, "o/r", out=io.StringIO(), cache_path=path)
    assert "landed" in json.loads(Path(path).read_text(encoding="utf-8"))["checks"]


def test_run_keeps_the_cache_between_runs_and_reads_only_the_last_14_days(tmp_path) -> None:
    gh, seen = _recording(_cache_world())
    path = str(tmp_path / "c.json")
    now = datetime(2026, 12, 30, 12, tzinfo=UTC)
    assert cd.run(D, now, "o/r", gh, out=io.StringIO(), cache_path=path) == 0
    assert json.loads(Path(path).read_text(encoding="utf-8"))["version"] == cd.CACHE_VERSION
    listing = next(a for a in seen if "commits?path=" in a[1])
    # last complete day 12-29, first judged 12-16, facts from 48 h before it
    assert "since=2026-12-14T00:00:00Z" in listing[1]


def test_run_with_a_failing_source_says_unknown_and_still_exits_zero(capsys) -> None:
    def gh(args: list[str]) -> str:
        raise RuntimeError("HTTP 502")

    assert cd.run(D, NOW, "o/r", gh=gh) == 0
    assert "unknown" in capsys.readouterr().out


def test_a_start_date_in_the_future_reports_no_complete_day(capsys) -> None:
    assert cd.run(date(2026, 12, 9), NOW, "o/r", gh=lambda a: "") == 0
    assert "no complete day yet" in capsys.readouterr().out


def test_the_daily_digest_runs_it_non_blocking_and_never_pushes() -> None:
    wf = (ROOT / ".github" / "workflows" / "daily-digest.yml").read_text(encoding="utf-8")
    steps = wf.split("      - name:")
    mine = [s for s in steps if "clean_day" in s]
    # restore the cache, the count, save the cache, the note line
    assert [s.split("\n")[0].strip()[:20] for s in mine] == [
        "Restore the clean-da",
        "Clean-day count (clo",
        "Keep the clean-day a",
        "Say in the note when",
    ]
    for s in mine:
        assert "continue-on-error: true" in s  # a report, never a gate
        assert "NTFY_TOPIC" not in s and "ntfy.sh" not in s
    code = (ROOT / "scripts" / "clean_day.py").read_text(encoding="utf-8")
    assert "NTFY_TOPIC" not in code and "ntfy.sh" not in code
    restore, count, save, _ = mine
    path = "path: ${{ runner.temp }}/clean_day_cache.json"
    assert path in restore and path in save
    assert "CLEAN_DAY_CACHE: ${{ runner.temp }}/clean_day_cache.json" in count
    assert "actions/cache/restore@" in restore and "actions/cache/save@" in save
    assert "restore-keys: clean-day-v1-" in restore  # caches are immutable: newest by prefix
    # an over-budget count still keeps what it read, but only on a run that sends the digest
    assert "if: always() && steps.guard.outputs.send == 'true'" in save
    assert "if: steps.guard.outputs.send == 'true'" in restore
    assert "if: always() && steps.guard.outputs.send == 'true'" in mine[3]
    # the job limit leaves room after a count that uses all of its 4 min
    job = int(re.search(r"^    timeout-minutes: (\d+)$", wf, re.M).group(1))
    assert job >= 4 + 3


def test_the_note_step_runs_after_a_failed_count_and_before_the_note_is_sent() -> None:
    wf = (ROOT / ".github" / "workflows" / "daily-digest.yml").read_text(encoding="utf-8")
    steps = wf.split("      - name:")
    i_count = next(i for i, s in enumerate(steps) if "id: clean" in s)
    i_note = next(i for i, s in enumerate(steps) if "--note-line" in s)
    i_send = next(i for i, s in enumerate(steps) if "NTFY_TOPIC" in s)
    assert i_count < i_note < i_send
    assert "CLEAN_DAY_STATUS: ${{ runner.temp }}/clean_day_status.json" in steps[i_count]
    note = steps[i_note]
    assert "always()" in note and "steps.clean.outcome" in note
    assert (
        '"${RUNNER_TEMP}/clean_day_status.json"' in note and '"${RUNNER_TEMP}/digest.txt"' in note
    )


def test_the_note_says_plainly_when_the_count_was_not_measured(tmp_path: Path) -> None:
    status = tmp_path / "s.json"
    # the step was killed by its time limit: no status at all, the outcome says so
    assert cd.note_line(str(status), "failure") == (
        "Clean-day count not measured today: the count step did not finish (failure)."
    )
    assert "did not finish (cancelled)" in cd.note_line(str(status), "cancelled")
    # finished but left nothing
    assert cd.note_line(str(status), "success") == (
        "Clean-day count not measured today: it left no result."
    )
    status.write_text("{not json", encoding="utf-8")
    assert "left no result" in cd.note_line(str(status), "success")
    # finished, but a source was not read
    cd.write_status(
        str(status), {"measured": False, "count": 0, "reason": "a source could not be read (x)"}
    )
    assert cd.note_line(str(status), "success") == (
        "Clean-day count not measured today: a source could not be read (x)."
    )
    # measured: no line in the note
    cd.write_status(str(status), {"measured": True, "count": 3, "reason": None})
    assert cd.note_line(str(status), "success") is None


def test_the_note_line_cli_appends_to_the_note_only_when_not_measured(tmp_path: Path) -> None:
    note = tmp_path / "digest.txt"
    note.write_text("22K today ...\n", encoding="utf-8")
    missing = str(tmp_path / "none.json")
    assert cd.main(["--note-line", missing, "--outcome", "failure", "--append", str(note)]) == 0
    assert note.read_text(encoding="utf-8").splitlines() == [
        "22K today ...",
        "Clean-day count not measured today: the count step did not finish (failure).",
    ]
    ok = tmp_path / "ok.json"
    cd.write_status(str(ok), {"measured": True, "count": 1, "reason": None})
    before = note.read_text(encoding="utf-8")
    assert cd.main(["--note-line", str(ok), "--outcome", "success", "--append", str(note)]) == 0
    assert note.read_text(encoding="utf-8") == before


def test_run_writes_a_measured_status_and_an_unread_source_with_its_reason(tmp_path: Path) -> None:
    hours = [t for t, _ in _every_3h()]
    st = tmp_path / "st.json"
    with (tmp_path / "o").open("w", encoding="utf-8") as fh:
        assert cd.run(D, NOW, "o/r", gh=_gh(hours, [], []), out=fh, status_path=str(st)) == 0
    assert json.loads(st.read_text(encoding="utf-8"))["measured"] is True

    def broken(args: list[str]) -> str:
        if args[:2] == ["run", "list"]:
            raise RuntimeError("HTTP 502 from runs")
        return _gh(hours, [], [])(args)

    out = tmp_path / "o2"
    with out.open("w", encoding="utf-8") as fh:
        cd.run(D, NOW, "o/r", gh=broken, out=fh, status_path=str(st))
    got = json.loads(st.read_text(encoding="utf-8"))
    assert got["measured"] is False and "runs: HTTP 502 from runs" in got["reason"]
    assert "a source could not be read (runs: HTTP 502 from runs)" in out.read_text("utf-8")


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def test_one_killed_call_is_retried_and_does_not_unread_the_source() -> None:
    calls = {"n": 0}

    def flaky(args: list[str]) -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("gh exit 143")
        return "ok"

    slept: list[float] = []
    gh = cd.guarded(flaky, budget_s=100, clock=_Clock(), sleep=slept.append)
    assert gh(["api", "x"]) == "ok" and calls["n"] == 2 and slept == [2.0]


def test_a_call_that_keeps_failing_unreads_its_source_after_three_tries() -> None:
    slept: list[float] = []

    def dead(args: list[str]) -> str:
        raise RuntimeError("gh exit 143")

    gh = cd.guarded(dead, budget_s=100, clock=_Clock(), sleep=slept.append)
    try:
        gh(["api", "x"])
        raise AssertionError("should have raised")
    except RuntimeError as exc:
        assert "failed 3 times" in str(exc)
    assert slept == [2.0, 4.0]


def test_a_spent_budget_stops_reading_and_says_so() -> None:
    clock = _Clock()

    def slow(args: list[str]) -> str:
        clock.t += 60.0  # each call takes a minute
        return ""

    hours = [t for t, _ in _every_3h()]
    inner = _gh(hours, [], [])

    def gh_slow(args: list[str]) -> str:
        slow(args)
        return inner(args)

    gh = cd.guarded(gh_slow, budget_s=150, clock=clock, sleep=lambda s: None)
    facts = cd.read_facts("o/r", _t(1, 0) - timedelta(hours=48), NOW, gh)
    assert any("time budget of 150 s ran out" in v for v in facts.errors.values())
    assert cd.evaluate(D, facts, NOW).state == "unknown"
