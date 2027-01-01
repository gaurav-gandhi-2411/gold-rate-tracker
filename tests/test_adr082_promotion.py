"""ADR 082's whole promotion path on SYNTHETIC records: look, announcement, switches, card, monitor, summary.

No real shadow entry is read: every record here is built in this file, and the runner is shown to refuse
before the registered day without reading a price."""

from __future__ import annotations

import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from ml import narrowing_block as nb
from ml import shadow_082 as sh

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import adr082_look_run as run
import apply_adr082_look as ap
import gg_digest
import look_adr082 as lk
import look_outcomes as lo
import ops_log

N_RETRO, N_LOOK, N_AFTER = 40, 15, 45
ENV = {"GITHUB_REPOSITORY": "owner/repo"}


# -- what the switches may be (used by tests/test_adr082_effect_guard.py too) ------------------------------


def switches(root: Path) -> tuple[str | None, str | None, list[str], bool]:
    """PROMOTED_BAND, PROMOTED_BAND_ON, PROMOTED_P4 and the page flag, as written in ``root``."""
    live = _load_live(root)
    flag = nb.flag_on((root / "flags.js").read_text(encoding="utf-8"))
    return live.PROMOTED_BAND, live.PROMOTED_BAND_ON, sorted(live.PROMOTED_P4), flag


def committed_winners(root: Path) -> tuple[list[str], list[str]]:
    """What the committed look results promote, worked out again from their numbers."""
    bands: list[str] = []
    windows: list[str] = []
    for look in run.LOOKS:
        path = root / "reports" / run.RESULT_FILES[look]
        if not path.exists():
            continue
        res = json.loads(path.read_text(encoding="utf-8"))
        won = ap.winner(look, res)
        if look == "bands":
            bands = won
        else:  # a P4 look builds on the committed looks before it
            assert sorted(res["passed_before"]) == sorted(windows), look
            windows += won
    return bands, windows


def _load_live(root: Path) -> Any:
    spec = importlib.util.spec_from_file_location(
        "adr082_live_copy", root / "ml" / "adr082_live.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# -- the synthetic world -----------------------------------------------------------------------------------


def _weekdays(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _entry(day: date, slot: int, last_fix: float, target: float | None, half: float) -> dict:
    off, hh, mm = sh.ISSUES["PM"][slot]
    # the look and the card read these fields; the names are the writer's (test below)
    issued = datetime(day.year, day.month, day.day, hh, mm, tzinfo=UTC) + timedelta(days=off)
    return {
        "id": f"PM|{day}|{slot}",
        "kind": "PM",
        "void": False,
        "slot": slot,
        "target_date": str(day),
        "target_fix_at": f"{day}T11:30:00Z",
        "issued_for": issued.isoformat().replace("+00:00", "Z"),
        "last_fix_at": f"{day - timedelta(days=1)}T11:30:00Z",
        "last_fix": last_fix,
        "centre_logret": 0.0,
        "p4_value": last_fix,
        "w_pre": 0.0,
        "half_e3c": half,
        "half_r4c": 0.002,  # far too narrow: this band always fails
        "target": target,
    }


def world(
    good_look: bool = True, bad_after: int = 0, seed: int = 42
) -> tuple[dict, list[dict], list[date]]:
    """(record, P3 folds, live target days). The live band is wider than E3c's +/-0.8%.

    ``good_look``: E3c is +/-0.8% and holds on 12 of the 15 look days, else it holds on 3 of them.
    After the look the band holds on 4 of 5 days, except that the first ``bad_after`` days all miss."""
    rng = np.random.default_rng(seed)
    days = _weekdays(date(2026, 1, 5), N_RETRO + N_LOOK + N_AFTER + 1)
    price, folds, entries = 11000.0, [], []
    for i in range(len(days) - 1):
        k = i - N_RETRO  # the live day's number; the look sees 0 to 14
        if k < 0:
            err = float(rng.normal(0, 0.012))
        else:
            if k < N_LOOK:
                hit = (k % 5 != 4) if good_look else (k % 5 == 0)
            else:
                hit = k - N_LOOK >= bad_after and k % 5 != 4
            err = (0.003 if hit else 0.0085 if good_look else 0.02) * (-1) ** k
        pm1 = round(price * math.exp(err), 2)
        folds.append(
            {"d0": str(days[i]), "d1": str(days[i + 1]), "pm0": price, "pm1": pm1, "ret": 0.0,
             "vol": 0.01, "p_up": 0.5, "retro": k < 0}
        )  # fmt: skip
        if k >= 0:
            entries += [_entry(days[i + 1], s, price, pm1, 0.008) for s in range(4)]
        price = pm1
    return {"rule_sha256": lk.RULE_SHA256, "entries": entries}, folds, days[N_RETRO + 1 :]


def at(rec: dict, folds: list[dict], day: date, slots: int = 3) -> tuple[dict, list[dict]]:
    """What is known at 09:00Z of ``day``: earlier fixes, and that day's first ``slots`` issues, unresolved."""
    entries = []
    for e in rec["entries"]:
        if e["target_date"] < str(day):
            entries.append(e)
        elif e["target_date"] == str(day) and e["slot"] < slots:
            entries.append({**e, "target": None, "target_date": str(day)})
    return {**rec, "entries": entries}, [f for f in folds if f["d1"] < str(day)]


def _ops_text(written: list[tuple[str, str, str]], when: datetime) -> str:
    ts = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    return "".join(
        json.dumps({"ts": ts, "source": s, "title": t, "body": b[: ops_log.MAX_BODY]}) + "\n"
        for s, t, b in written
    )


@pytest.fixture
def ops(monkeypatch) -> list[tuple[str, str, str]]:
    written: list[tuple[str, str, str]] = []

    def append(entry: str, _repo: str, _message: str, _gh: Any) -> None:
        e = json.loads(entry)
        written.append((e["source"], e["title"], e["body"]))

    monkeypatch.setattr(ops_log, "append_entry", append)
    return written


def _copy(tmp_path: Path) -> Path:
    """The files the promotion change touches, switched off, in a scratch root."""
    root = tmp_path / "site"
    for rel in ("ml/adr082_live.py", "flags.js"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, root / rel)
    (root / "reports").mkdir()
    live = root / "ml/adr082_live.py"
    text = live.read_text(encoding="utf-8")
    for name, off in (("PROMOTED_BAND", "None"), ("PROMOTED_BAND_ON", "None")):
        text = re.sub(
            rf"^({name}: str \| None = ).*?(?=\s*(#|$))", rf"\g<1>{off}", text, flags=re.M
        )
    text = re.sub(
        r"^(PROMOTED_P4: frozenset\[str\] = ).*?(?=  #)", r"\g<1>frozenset()", text, flags=re.M
    )
    live.write_text(text, encoding="utf-8")
    flags = root / "flags.js"
    flags.write_text(
        flags.read_text(encoding="utf-8").replace(
            "narrowing_range: true,", "narrowing_range: false,"
        ),
        encoding="utf-8",
    )
    assert switches(root) == (None, None, [], False)
    return root


def _take_look(rec: dict, folds: list[dict], tmp_path: Path) -> tuple[str, dict]:
    out = io.StringIO()
    assert run.process(rec, folds, "", tmp_path / "none", ENV, out) == 0
    text = out.getvalue()
    line = next(x for x in text.splitlines() if x.startswith(f"{run.RESULT_TAG} bands "))
    return text, json.loads(line.split(" ", 2)[2])


def _digest(ops_text: str, taken: datetime, tmp_path: Path) -> list[str]:
    """The daily summary's lines, through the same two scripts the workflow runs."""
    spec = importlib.util.spec_from_file_location(
        "digest_fixture", ROOT / "tests/test_gg_digest.py"
    )
    assert spec is not None and spec.loader is not None
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    note = taken + timedelta(hours=21)
    looks = tmp_path / "looks.txt"
    lines = lo.lines_since(ops_text, taken - timedelta(hours=3), note)
    looks.write_text("".join(f"{x}\n" for x in lines), encoding="utf-8")
    (tmp_path / "digest").mkdir()
    root = fixture._repo(tmp_path / "digest")
    now = datetime(2026, 11, 5, 21, 0, tzinfo=UTC)
    return gg_digest.daily(root, now, gg_digest.read_looks(looks)).splitlines()


# -- the path ------------------------------------------------------------------------------------------------


def test_a_passing_band_goes_from_the_look_to_the_card_the_monitor_and_the_summary(
    tmp_path, ops
) -> None:
    rec, folds, days = world(bad_after=12)
    look_day, taken = (
        days[N_LOOK - 1],
        datetime.combine(days[N_LOOK - 1], datetime.min.time(), UTC)
        + timedelta(hours=17, minutes=10),
    )
    known, known_folds = at(rec, folds, days[N_LOOK], slots=0)

    # 1. the look, on the runner
    printed, res = _take_look(known, known_folds, tmp_path)
    assert (
        res["promoted"] == "E3c" and res["paired_days"] == 15 and res["last_day"] == str(look_day)
    )
    assert [t for _s, t, _b in ops] == ["look taken: adr082:bands"]  # P4 has only counts yet
    assert "p4: counts only" in printed
    left = lo.counts_line(printed, taken, taken)  # the taken look is out of the counts line
    assert left is not None and "narrower range" not in left and "P4 forecast" in left
    for e in known["entries"]:  # a public log: aggregates, never a rate
        assert str(e["last_fix"]) not in printed and str(e["target"]) not in printed

    # 2. the daily summary says it once, with its numbers, also when the entry was written twice
    note = _digest(_ops_text(ops * 2, taken), taken, tmp_path)
    assert sum("Model look taken" in x for x in note) == 1
    assert note[-1] == (
        "Model look taken (ADR 082, narrower range read): the narrower range PASSED, over 15 days (aim "
        f"80%) E3c held 80% at {res['bands']['E3c']['width_ratio']:.2f}x today's width. "
        "Details are in the ops log."
    )

    # 3. the outcome: two constants, the flag and the result file, nothing else
    root = _copy(tmp_path)
    before = (root / ap.LIVE).read_text(encoding="utf-8").splitlines()
    assert ap.apply("bands", res, root, look_day) == ["E3c"]
    after = (root / ap.LIVE).read_text(encoding="utf-8").splitlines()
    changed = [b for a, b in zip(before, after, strict=True) if a != b]
    assert len(changed) == 2 and all(x.startswith("PROMOTED_BAND") for x in changed)
    first_day = days[N_LOOK]
    assert switches(root) == ("E3c", str(first_day), [], True)
    assert committed_winners(root) == (["E3c"], [])

    # 4. the card's data the next morning: ranges only, accepted by the page's own validator
    live = _load_live(root)
    data = tmp_path / "data"
    data.mkdir()
    plain = {"current_22k": 13000, "next_fix": {"pred": 1.5}}
    (data / "forecast.json").write_text(json.dumps(plain, indent=2) + "\n", encoding="utf-8")
    flags = (root / "flags.js").read_text(encoding="utf-8")

    def morning(day: date, page: bool = False) -> tuple[bool, dict]:
        r, f = at(rec, folds, day)
        (data / sh.SHADOW_PATH.name).write_text(json.dumps(r), encoding="utf-8")
        (data / "nextfix_p3_oos.json").write_text(json.dumps({"folds": f}), encoding="utf-8")
        now = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)
        shown = live.publish_card(data, now, flags)
        fc = json.loads((data / "forecast.json").read_text(encoding="utf-8"))
        block = fc.pop("narrowing", None)
        assert fc == plain and (block is not None) == shown  # no other number of the page moved
        if block is not None:
            assert nb.is_valid(block, now) and "centre" not in json.dumps(block)
            if page:  # slow: it starts node
                _page_accepts(block, now, tmp_path)
        return shown, block or {}

    shown, block = morning(first_day, page=True)
    assert shown and block["band"] == "E3c" and len(block["slots"]) == 3
    assert block["live_record"] is None  # no live day yet: the page then claims nothing

    # 5. the monitor: from the first live day, silent before the 10th, then it removes a bad band for good
    state = data / "model_demotion_state__adr082_band_card.json"
    history = [morning(d)[0] for d in days[N_LOOK + 1 : N_LOOK + 13]]
    shown_days = history.index(False)
    assert history[:9] == [True] * 9 and 9 <= shown_days < 12
    assert not any(history[shown_days:])
    assert json.loads(state.read_text(encoding="utf-8"))["demoted"] is True
    assert morning(days[N_LOOK + 40])[0] is False  # sticky, although the later days were good


def test_a_good_band_stays_up_and_its_30_day_alert_reaches_the_summary_only(tmp_path, ops) -> None:
    rec, folds, days = world()
    known, known_folds = at(rec, folds, days[N_LOOK], slots=0)
    _printed, res = _take_look(known, known_folds, tmp_path)
    root = _copy(tmp_path)
    ap.apply("bands", res, root, days[N_LOOK - 1])
    live = _load_live(root)
    data = tmp_path / "r" / "data"
    data.mkdir(parents=True)
    (data / "forecast.json").write_text("{}\n", encoding="utf-8")
    flags = (root / "flags.js").read_text(encoding="utf-8")
    for n, day in enumerate(days[N_LOOK : N_LOOK + 44]):
        r, f = at(rec, folds, day)
        if n >= 13:  # every fix now lands inside: far above the 95% limit, a reason to alert only
            for e in r["entries"]:
                if e["target"] is not None and e["target_date"] > str(days[N_LOOK + 3]):
                    e["target"] = e["p4_value"] * 1.001
        (data / sh.SHADOW_PATH.name).write_text(json.dumps(r), encoding="utf-8")
        (data / "nextfix_p3_oos.json").write_text(json.dumps({"folds": f}), encoding="utf-8")
        now = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)
        assert live.publish_card(data, now, flags) is True, day
        alert = gg_digest.band_alert_lines(tmp_path / "r", now + timedelta(hours=5))
        assert len(alert) <= 1 and (not alert or n >= 30)
    assert "stayed inside it on 30 of the last 30 days" in alert[0]
    block = json.loads((data / "forecast.json").read_text(encoding="utf-8"))["narrowing"]
    assert block["live_record"]["n"] == 43 and block["live_record"]["k"] > 40


def test_a_failing_look_changes_nothing_and_says_so_in_one_line(tmp_path, ops) -> None:
    rec, folds, days = world(good_look=False)
    known, known_folds = at(rec, folds, days[N_LOOK], slots=0)
    _printed, res = _take_look(known, known_folds, tmp_path)
    assert res["promoted"] is None
    root = _copy(tmp_path)
    before = {rel: (root / rel).read_bytes() for rel in (ap.LIVE, "flags.js")}
    assert ap.apply("bands", res, root, days[N_LOOK - 1]) == []
    assert {rel: (root / rel).read_bytes() for rel in before} == before
    assert [p.name for p in (root / "reports").iterdir()] == ["adr082_band_look.json"]
    # the price run's card step still opens no file
    assert _load_live(root).publish_card(tmp_path / "absent", datetime.now(UTC)) is False
    taken = datetime(2026, 4, 1, 17, 10, tzinfo=UTC)
    note = _digest(_ops_text(ops, taken), taken, tmp_path)
    assert note[-1].startswith(
        "Model look taken (ADR 082, narrower range read): no narrower range passed and nothing changes, "
        "over 15 days (aim 80%) E3c held 20% at "
    )
    assert note[-1].endswith("Details are in the ops log.") and "R4c held" in note[-1]


def test_nothing_is_scored_before_the_day_or_twice_or_with_an_unreadable_log(
    tmp_path, ops, monkeypatch
) -> None:
    rec, folds, days = world()
    early, early_folds = at(rec, folds, days[N_LOOK - 1], slots=0)  # 14 paired days
    for e in early["entries"]:  # any price read would raise KeyError, reported as FAILED
        for key in ("last_fix", "p4_value", "half_e3c", "half_r4c", "centre_logret"):
            del e[key]
    out = io.StringIO()
    assert run.process(early, early_folds, "", tmp_path, {}, out) == 0
    assert "bands: counts only, 14 paired days; the look needs 15" in out.getvalue() and ops == []
    # the daily summary reads these very lines (scripts/look_outcomes.py)
    noon = datetime(2026, 5, 1, 12, tzinfo=UTC)
    counts = lo.counts_line(out.getvalue(), noon, noon + timedelta(hours=2))
    assert counts is not None and "narrower range 14 of 15 days, P4 forecast" in counts

    rec, folds, days = world()  # again: the entries above lost their prices
    due, due_folds = at(rec, folds, days[N_LOOK], slots=0)
    calls: list[str] = []
    real = lk.band_look
    monkeypatch.setattr(lk, "band_look", lambda *a: calls.append("bands") or real(*a))

    def go(ops_text: str | None) -> tuple[int, str]:
        said = io.StringIO()
        return run.process(due, due_folds, ops_text, tmp_path, ENV, said), said.getvalue()

    rc, said = go(None)  # the ops log is unreadable: loud, and nothing computed
    assert rc == 1 and "nothing computed" in said
    rc, said = go(_ops_text([(run.SOURCE, run.title("bands"), "x")], datetime.now(UTC)))
    assert rc == 0 and "bands: look already taken" in said
    (tmp_path / run.RESULT_FILES["bands"]).write_text("{}", encoding="utf-8")
    rc, said = go("")
    assert rc == 0 and "bands: look already taken" in said
    assert calls == [] and ops == []
    (tmp_path / run.RESULT_FILES["bands"]).unlink()  # and the same input is a look otherwise
    rc, said = go("")
    assert rc == 0 and calls == ["bands"] and len(ops) == 1 and run.RESULT_TAG in said


def test_a_look_that_cannot_be_saved_prints_no_result_and_fails(tmp_path, monkeypatch) -> None:
    rec, folds, days = world()
    due, due_folds = at(rec, folds, days[N_LOOK], slots=0)

    def fail(*_a: Any) -> None:
        raise ops_log.OpsLogWriteError("no")

    monkeypatch.setattr(ops_log, "append_entry", fail)
    for remote, saved in (("", False), (None, False), ("landed", True)):
        text = (
            _ops_text([(run.SOURCE, run.title("bands"), "x")], datetime.now(UTC))
            if remote == "landed"
            else remote
        )
        monkeypatch.setattr(run, "_read_ops", lambda *_a, text=text: text)
        out = io.StringIO()
        rc = run.process(due, due_folds, "", tmp_path, ENV, out)
        assert (rc == 0) == saved and (run.RESULT_TAG in out.getvalue()) == saved
        assert saved or "PASSED" not in out.getvalue()
    out = io.StringIO()  # outside Actions there is nowhere to save it
    assert run.process(due, due_folds, "", tmp_path, {}, out) == 1
    assert run.RESULT_TAG not in out.getvalue()


def test_a_dry_run_saves_nothing(tmp_path, ops) -> None:
    rec, folds, days = world()
    out = io.StringIO()
    due = at(rec, folds, days[N_LOOK], slots=0)
    assert run.process(*due, "", tmp_path, ENV, out, dry_run=True) == 0
    assert run.RESULT_TAG in out.getvalue() and ops == []


@pytest.mark.parametrize(
    ("taken", "rc"),
    [
        ({}, 1),
        ({"bands": "x"}, 1),
        ({"p4-60": "none"}, 1),
        ({"bands": "x", "p4-60": "none", "p4-100": "after_us_close"}, 1),
        ({"bands": "x", "p4-60": "none", "p4-100": "none", "p4-150": "none"}, 0),
        ({"bands": "x", "p4-60": "after_us_close+after_morning_rate"}, 0),  # nothing left to test
        ({"p4-60": "after_us_close+after_morning_rate"}, 1),
        ({"bands": "x", "p4-60": "?"}, 2),  # unreadable: never guessed
    ],
)
def test_the_already_taken_check_is_true_only_when_no_look_is_left(taken, rc, monkeypatch) -> None:
    text = _ops_text(
        [(run.SOURCE, run.title(k), f"y, passed so far={v}") for k, v in taken.items()],
        datetime.now(UTC),
    )
    monkeypatch.setattr(run, "_read_ops", lambda *_a: text)
    monkeypatch.setattr(run, "committed", lambda _r: set())
    assert run.main(["--check-done"]) == rc


def test_the_workflows_own_command_runs_from_a_plain_shell(tmp_path) -> None:
    """As the runner starts it: no PYTHONPATH, so the script must find ``ml`` itself."""
    rec, folds, days = world()
    early, early_folds = at(rec, folds, days[5], slots=0)
    (tmp_path / "rec.json").write_text(json.dumps(early), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "GITHUB_REPOSITORY")}

    def go(name: str, given: list[dict]) -> subprocess.CompletedProcess[str]:
        (tmp_path / name).write_text(json.dumps({"folds": given}), encoding="utf-8")
        cmd = ["scripts/adr082_look_run.py", "--record", str(tmp_path / "rec.json")]
        return subprocess.run(
            [sys.executable, *cmd, "--folds", str(tmp_path / name)],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
        )  # fmt: skip

    got = go("folds.json", early_folds)  # no repository here, so it stops at the unread ops log
    assert got.returncode == 1 and "ops log unreadable; nothing computed" in got.stdout, got.stderr
    got = go("none.json", [])
    assert got.returncode == 1 and "no live model record" in got.stdout, got.stderr


def test_an_error_in_a_look_is_reported_without_its_text(tmp_path, ops, monkeypatch) -> None:
    def leak(*_a: Any) -> None:
        raise ValueError("fix 13123.45")

    monkeypatch.setattr(lk, "band_look", leak)
    out = io.StringIO()
    assert (
        run.process({"rule_sha256": lk.RULE_SHA256, "entries": []}, [], "", tmp_path, {}, out) == 1
    )
    assert "bands: FAILED (ValueError)" in out.getvalue() and "13123" not in out.getvalue()
    assert ops == []


def test_p4s_outcome_switches_only_the_windows_that_passed(tmp_path, ops) -> None:
    from tests.test_look_adr082 import p4_world

    rec, folds = p4_world(n_days=60)
    res = lk.p4_look(rec, folds)
    assert res["promoted_in"] == list(lk.P4_WINDOWS)
    sentence = run.p4_sentence(res)
    assert ";" not in sentence and len(sentence) <= lo.MAX_VERDICT_082, len(sentence)
    assert sentence.startswith(
        "P4 PASSED after the US close and in the morning: after the US close 0."
    )
    root = _copy(tmp_path)
    assert ap.apply("p4-60", res, root, None) == list(lk.P4_WINDOWS)
    assert switches(root) == (
        None,
        None,
        sorted(lk.P4_WINDOWS),
        False,
    )  # the page flag is the band's
    worse = lk.p4_look(*p4_world(n_days=60, p4_better=False))
    assert run.p4_sentence(worse).startswith(
        "P4 has not passed yet, nothing changes and the next look is at 100 days: "
    )
    last = run.p4_sentence({**worse, "look": 150})
    assert last.startswith("P4 did not pass and nothing changes, this was the last look: ")
    assert max(len(last), len(run.p4_sentence(worse))) <= lo.MAX_VERDICT_082
    assert ap.winner("p4-60", worse) == []
    with pytest.raises(ValueError, match="not a complete P4 look"):
        ap.winner("p4-100", worse)
    old = {k: v for k, v in worse.items() if k != "interpretation_6_sha256"}  # a look at 20 days
    with pytest.raises(ValueError, match="another rule"):
        ap.winner("p4-60", old)


def test_a_window_that_passes_at_a_later_look_joins_the_one_that_passed_before(tmp_path) -> None:
    from tests.test_look_adr082 import p4_world

    a, b = lk.P4_WINDOWS
    rec, folds = p4_world(n_days=101)
    first = lk.p4_look(rec, folds)
    first["windows"][b]["dm"]["p"], first["promoted_in"] = 0.4, [a]
    second = lk.p4_look(rec, folds, 100, (a,))
    root = _copy(tmp_path)
    with pytest.raises(ValueError, match="on already"):  # the first look was never applied
        ap.apply("p4-100", second, root, None)
    assert switches(root)[2] == [] and not list((root / "reports").iterdir())
    assert ap.apply("p4-60", first, root, None) == [a]
    assert switches(root)[2] == [a] and committed_winners(root) == ([], [a])
    assert ap.apply("p4-100", second, root, None) == [b]
    assert switches(root)[2] == sorted([a, b]) and committed_winners(root) == ([], [a, b])


def test_the_runner_takes_p4s_looks_in_order_and_remembers_what_passed(tmp_path, ops) -> None:
    from tests.test_look_adr082 import p4_world

    a, b = lk.P4_WINDOWS
    rec, folds = p4_world(n_days=101, p4_better=False)
    for e in rec["entries"]:  # P4 is exact after the US close only
        if e["slot"] == 0 and e["kind"] == "PM":
            e["centre_logret"] = math.log(e["target"] / e["last_fix"])
    now = datetime.now(UTC)

    def go(n_days: int) -> str:
        keep = {f["d1"] for f in folds[:n_days]}
        known = {**rec, "entries": [e for e in rec["entries"] if e["target_date"] in keep]}
        ops_text = _ops_text([(run.SOURCE, run.title("bands"), "x"), *ops], now)
        out = io.StringIO()
        assert run.process(known, folds[:n_days], ops_text, tmp_path, ENV, out) == 0
        return out.getvalue()

    early = go(59)
    counted = f"adr082-look: p4: counts only, {a}: 59 paired days, {b}: 59 paired days; the P4 look needs 60"
    assert counted in early and early.count("p4:") == 1 and ops == []
    at60 = go(60)
    assert f"{run.RESULT_TAG} p4-60 " in at60 and "the P4 look needs 100" in at60
    assert [t for _s, t, _b in ops] == ["look taken: adr082:p4-60"]
    assert ops[0][2].endswith(f", passed so far={a}") and len(ops[0][2]) <= ops_log.MAX_BODY
    between = go(99)  # the same look is not taken again, and only the open window is counted
    assert f"p4: counts only, {b}: 99 paired days; the P4 look needs 100" in between
    assert run.RESULT_TAG not in between and len(ops) == 1
    at100 = go(100)
    assert f"{run.RESULT_TAG} p4-100 " in at100 and ops[1][2].endswith(f", passed so far={a}")
    taken = lo.lines_since(_ops_text(ops, now), now - timedelta(hours=1), now)
    assert any(
        "ADR 082, P4 forecast, 60 days read): P4 PASSED after the US close" in x for x in taken
    )
    assert any("100 days read): P4 has not passed yet" in x for x in taken)
    # an outage: both looks are due in one run, and the second still knows what the first decided
    ops.clear()
    both = go(100)
    assert [t[-6:] for _s, t, _b in ops] == [":p4-60", "p4-100"] and both.count(run.RESULT_TAG) == 2
    res = json.loads(
        [x for x in both.splitlines() if x.startswith(run.RESULT_TAG)][1].split(" ", 2)[2]
    )
    assert res["passed_before"] == [a] and list(res["windows"]) == [b]
    # an earlier look that does not say what passed: nothing is computed
    ops[:] = [(run.SOURCE, run.title("p4-60"), "cut off")]
    out = io.StringIO()
    assert run.process(rec, folds, _ops_text(ops, now), tmp_path, ENV, out) == 1
    assert "nothing computed" in out.getvalue() and run.RESULT_TAG not in out.getvalue()


def test_a_p4_look_that_cannot_be_saved_holds_back_the_next_one(tmp_path, monkeypatch) -> None:
    from tests.test_look_adr082 import p4_world

    monkeypatch.setattr(run, "_save", lambda *_a: False)
    rec, folds = p4_world(n_days=101)
    out = io.StringIO()
    bands = _ops_text([(run.SOURCE, run.title("bands"), "x")], datetime.now(UTC))
    assert run.process(rec, folds, bands, tmp_path, ENV, out) == 1
    assert "p4-60: the look could not be saved" in out.getvalue() and "p4-100" not in out.getvalue()


def test_a_result_that_disagrees_with_its_own_numbers_is_refused(tmp_path) -> None:
    rec, folds, days = world()
    res = json.loads(
        json.dumps(lk.band_look(*at(rec, folds, days[N_LOOK], slots=0)), default=float)
    )
    root = _copy(tmp_path)
    bad: list[dict] = []
    for change in (
        lambda r: r.update(promoted="R4c"),
        lambda r: r.update(promoted=None),
        lambda r: r.update(rule_sha256="0" * 64),
        lambda r: r.update(paired_days=14),
        lambda r: r["bands"]["E3c"].update(coverage=0.95),
        lambda r: r["bands"]["E3c"]["dm"].update(p=0.03),
        lambda r: r["bands"]["E3c"]["dm"].update(p=float("nan")),
        lambda r: r["bands"]["E3c"].update(mean_width_ln=9.0),
        lambda r: r["bands"]["E3c"].update(mean_winkler=9.0),
        lambda r: r["bands"].pop("R4c"),
    ):
        r = json.loads(json.dumps(res))
        change(r)
        bad.append(r)
    for r in bad:
        with pytest.raises(ValueError):
            ap.apply("bands", r, root, days[N_LOOK])
    assert switches(root) == (None, None, [], False) and not list((root / "reports").iterdir())
    # one switch on already: refused, and no other file is left half changed
    for rel, off, on in (
        ("flags.js", "narrowing_range: false,", "narrowing_range: true,"),
        (ap.LIVE, "PROMOTED_BAND_ON: str | None = None", 'PROMOTED_BAND_ON: str | None = "x"'),
    ):
        path = root / rel
        clean = path.read_bytes()
        assert clean.decode("utf-8").count(off) == 1
        path.write_bytes(clean.decode("utf-8").replace(off, on).encode("utf-8"))
        before = {r: (root / r).read_bytes() for r in (ap.LIVE, "flags.js")}
        with pytest.raises(ValueError, match="on already"):
            ap.apply("bands", res, root, days[N_LOOK])
        assert {r: (root / r).read_bytes() for r in before} == before
        assert not list((root / "reports").iterdir())
        path.write_bytes(clean)
    ap.apply("bands", res, root, days[N_LOOK])
    with pytest.raises(ValueError, match="on already"):
        ap.apply("bands", res, root, days[N_LOOK])


def test_the_winner_needs_the_wilson_interval_and_the_joint_p_value_rule() -> None:
    rec, folds, days = world()
    res = json.loads(
        json.dumps(lk.band_look(*at(rec, folds, days[N_LOOK], slots=0)), default=float)
    )
    # 73% is inside the coverage range, but over 400 days its interval leaves out 80%
    many = json.loads(json.dumps(res))
    many["paired_days"] = 400
    many["bands"]["E3c"]["coverage"] = 0.73
    lo_, hi = lk.wilson(0.73 * 400, 400)
    assert lk.COVERAGE_RANGE[0] <= 0.73 <= lk.COVERAGE_RANGE[1] and hi < lk.NOMINAL, (lo_, hi)
    with pytest.raises(ValueError, match="its numbers say None"):
        ap.winner("bands", many)
    assert ap.winner("bands", {**many, "promoted": None}) == []
    from tests.test_look_adr082 import p4_world

    p4 = json.loads(json.dumps(lk.p4_look(*p4_world(n_days=60)), default=float))
    a, b = lk.P4_WINDOWS
    for pa, pb, wins in ((0.001, 0.2, []), (0.001, 0.0019, [a, b]), (0.0003, 0.2, [a])):
        p4["windows"][a]["dm"]["p"], p4["windows"][b]["dm"]["p"] = pa, pb
        p4["promoted_in"] = wins
        assert ap.winner("p4-60", p4) == wins


@pytest.mark.parametrize(
    ("merged", "first"),
    [("2027-01-05", "2027-01-06"), ("2027-01-08", "2027-01-11"), ("2027-01-09", "2027-01-11")],
)
def test_the_first_counted_day_is_the_next_weekday(merged: str, first: str) -> None:
    assert ap.first_target_day(date.fromisoformat(merged)) == first


def test_the_synthetic_entry_has_the_writers_field_names() -> None:
    src = (ROOT / "ml" / "shadow_082.py").read_text(encoding="utf-8")
    for key in _entry(date(2026, 3, 3), 0, 1.0, None, 0.01):
        assert f'"{key}"' in src, key


# -- the workflow ----------------------------------------------------------------------------------------------


def test_the_look_workflow_is_read_only_daily_and_stops_once_no_look_is_left() -> None:
    text = (ROOT / ".github/workflows/adr082-look.yml").read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf.get("on", wf.get(True))
    assert set(on) == {"workflow_dispatch", "schedule"} and len(on["schedule"]) == 1
    assert wf["permissions"] == {"contents": "read"}
    assert wf["jobs"]["look"]["permissions"] == {"contents": "write"}  # the ops-log branch only
    for forbidden in (
        "upload-artifact",
        "git push",
        "git commit",
        "gh pr",
        "ntfy",
        "NTFY",
        "--dry-run",
    ):
        assert forbidden not in text, forbidden
    assert on["schedule"] == [{"cron": "10 17 * * *"}]  # check-price starts it from 17:40
    assert wf["concurrency"] == {"group": "adr082-look", "cancel-in-progress": False}
    steps = wf["jobs"]["look"]["steps"]
    assert steps[0]["with"] == {"persist-credentials": False}
    assert (
        "--check-done" in steps[1]["run"] and 'GITHUB_EVENT_NAME}" = "schedule"' in steps[1]["run"]
    )
    assert all(s["if"] == "steps.done.outputs.skip != 'true'" for s in steps[2:])
    assert steps[-1]["run"] == "python scripts/adr082_look_run.py --record data/adr082_shadow.json"


def test_the_already_taken_check_needs_only_the_standard_library() -> None:
    """The runner's own python runs it, before any package is installed."""
    code = (
        "import sys; sys.modules['numpy'] = None; sys.argv = ['x', '--check-done'];"
        f"sys.path.insert(0, {str(ROOT / 'scripts')!r});"
        "import adr082_look_run as r; raise SystemExit(r.main(['--check-done']))"
    )
    env = {k: v for k, v in __import__("os").environ.items() if k != "GITHUB_REPOSITORY"}
    p = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60
    )
    assert p.returncode == 2 and "ops log unreadable" in p.stdout, p.stderr


def _page_accepts(block: dict, now: datetime, tmp_path: Path) -> None:
    if shutil.which("node") is None:
        return
    f = tmp_path / "block.json"
    f.write_text(json.dumps([block]), encoding="utf-8")
    cli = ROOT / "tests/helpers/narrowing_validate_cli.js"
    got = subprocess.run(
        ["node", str(cli), str(f), str(int(now.timestamp() * 1000))],
        capture_output=True, text=True, timeout=60, check=True,
    ).stdout.split()  # fmt: skip
    assert got == ["valid"]
