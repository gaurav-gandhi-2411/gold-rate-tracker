"""ml/narrowing_block.py: the producer of forecast.json's "narrowing" block (#4682, brief A3).

What must hold: with the flag OFF (today) nothing changes; with the flag on, a valid source becomes a
block the REAL page validator accepts (checked by running app.js under node), and an invalid source
is never written."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from ml import narrowing_block as nb

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 21, 5, 35, tzinfo=UTC)
FLAG_ON = "const FEATURE_FLAGS = Object.freeze({\n  narrowing_range: true,\n});\n"


def source(**over: object) -> dict:
    s: dict = {
        "band": "R4c",
        "target_kind": "am",
        "target_fix_at": "2026-12-21T06:30:00Z",
        "slots": [
            {"issue_at": "2026-12-20T22:15:00Z", "lo": 11380.4, "hi": 11520.6, "centre": 11450.5},
            {"issue_at": "2026-12-21T01:00:00Z", "lo": 11400.2, "hi": 11505.1, "centre": 11452.0},
            {"issue_at": "2026-12-21T03:30:00Z", "lo": 11420.0, "hi": 11490.0, "centre": 11455.0},
            {"issue_at": "2026-12-21T05:30:00Z", "lo": 11431.0, "hi": 11479.0, "centre": 11455.0},
        ],
        "next_issue_at": None,
        "live_days": [{"lo": 100, "hi": 110, "fix": 105}] * 9
        + [{"lo": 100, "hi": 110, "fix": 111}],
    }
    s.update(over)
    return s


def write(tmp_path: Path, obj: object) -> Path:
    p = tmp_path / nb.SOURCE_NAME
    p.write_text(json.dumps(obj), encoding="utf-8")
    return p


# --- the flag: off today, and off means untouched ---------------------------------------------------


def test_the_real_flags_js_is_the_one_read() -> None:
    # When it may be on: tests/test_adr082_effect_guard.py.
    text = (ROOT / "flags.js").read_text(encoding="utf-8")
    assert nb.FLAGS_JS == ROOT / "flags.js" and nb.flag_on(text) is (
        "narrowing_range: true" in text
    )


@pytest.mark.parametrize(
    ("text", "on"),
    [
        (FLAG_ON, True),
        ("narrowing_range: false,", False),
        ("narrowing_range:true", True),
        ("other_flag: true,", False),  # absent = off
        ("", False),
        ("not_narrowing_range: true", False),
    ],
)
def test_flag_parsing(text: str, on: bool) -> None:
    assert nb.flag_on(text) is on


def test_flag_off_returns_the_same_object_even_with_a_valid_source(
    tmp_path: Path, monkeypatch
) -> None:
    fc = {"predicted_22k": 1}
    path = write(tmp_path, source())
    assert nb.attach(fc, NOW, flags_js="narrowing_range: false", source_path=path) is fc
    off = tmp_path / "flags.js"
    off.write_text("narrowing_range: false,", encoding="utf-8")
    monkeypatch.setattr(nb, "FLAGS_JS", off)
    assert nb.attach(fc, NOW, source_path=path) is fc  # read from the file


def test_flag_on_without_a_source_returns_the_same_object(tmp_path: Path) -> None:
    fc = {"predicted_22k": 1}
    assert nb.attach(fc, NOW, flags_js=FLAG_ON, source_path=tmp_path / "absent.json") is fc


def test_today_forecast_json_bytes_are_unchanged_by_the_hook() -> None:
    """The committed forecast.json, passed through attach with the real flags.js and the real data/
    directory (no source file exists), serialises to the same bytes."""
    path = ROOT / "data" / "forecast.json"
    fc = json.loads(path.read_text(encoding="utf-8"))
    assert not (ROOT / "data" / nb.SOURCE_NAME).exists()
    out = nb.attach(fc, NOW)
    assert out is fc
    assert json.dumps(out, indent=2) + "\n" == json.dumps(fc, indent=2) + "\n"


# --- building the block -----------------------------------------------------------------------------


def test_build_a_valid_block(tmp_path: Path) -> None:
    out = nb.attach({"x": 1}, NOW, flags_js=FLAG_ON, source_path=write(tmp_path, source()))
    b = out["narrowing"]
    assert out["x"] == 1
    assert b["issued_at"] == "2026-12-21T05:30:00Z"  # the last slot is the current one
    assert b["unit"] == "rs_per_g_22k"
    assert [s["hours_to_fix"] for s in b["slots"]] == [8.25, 5.5, 3.0, 1.0]
    assert b["slots"][0] == {
        "issue_at": "2026-12-20T22:15:00Z",
        "hours_to_fix": 8.25,
        "lo": 11380,
        "hi": 11521,
        "centre": 11450,  # round half to even, as Python rounds; whole rupees
    }
    assert b["live_record"] == {"n": 10, "k": 9}
    assert nb.is_valid(b, NOW)


def test_a_source_without_a_centre_publishes_the_range_only() -> None:
    src = source()
    for s in src["slots"]:
        del s["centre"]
    b = nb.build(src, NOW)
    assert b is not None and "centre" not in json.dumps(b)
    assert (b["slots"][0]["lo"], b["slots"][0]["hi"]) == (11380, 11521)
    b["slots"][0]["centre"] = None
    assert not nb.is_valid(b, NOW)  # absent is the only accepted "none", as on the page


def test_empty_slots_give_the_empty_state_issued_now() -> None:
    b = nb.build(source(slots=[], next_issue_at="2026-12-21T06:00:00Z"), NOW)
    assert b is not None
    assert b["slots"] == [] and b["issued_at"] == "2026-12-21T05:35:00Z"


def test_live_record_counts_inclusive_ends_and_is_null_with_no_day() -> None:
    assert nb.live_record([]) is None
    assert nb.live_record([{"lo": 1, "hi": 2, "fix": 2}, {"lo": 1, "hi": 2, "fix": 1}]) == {
        "n": 2,
        "k": 2,
    }
    assert nb.live_record([{"lo": 1, "hi": 2, "fix": 2.01}]) == {"n": 1, "k": 0}
    assert nb.live_record([{"lo": 1, "hi": 2}]) is None  # a day without a fix is not scored


INVALID = {
    "lo above hi": lambda s: s["slots"][-1].update(lo=11500, hi=11400),
    "centre outside": lambda s: s["slots"][-1].update(centre=12000),
    "slots out of order": lambda s: s["slots"].reverse(),
    "slot after the fix": lambda s: s["slots"][-1].update(issue_at="2026-12-21T07:00:00Z"),
    "stale (last slot 4 h old)": lambda s: s.update(slots=s["slots"][:2]),
    "unknown band": lambda s: s.update(band="R4"),
    "bad kind": lambda s: s.update(target_kind="noon"),
    "fix not ISO": lambda s: s.update(target_fix_at="tomorrow"),
    "fix too far": lambda s: s.update(target_fix_at="2026-12-24T06:30:00Z"),
    "next issue before issued": lambda s: s.update(next_issue_at="2026-12-21T01:00:00Z"),
    "nan price": lambda s: s["slots"][-1].update(lo=float("nan")),
    "string price": lambda s: s["slots"][-1].update(hi="11479"),
    "missing key": lambda s: s.pop("band"),
    "too many slots": lambda s: s.update(
        slots=[
            {
                "issue_at": f"2026-12-21T0{h // 2}:{'30' if h % 2 else '00'}:00Z",
                "lo": 1,
                "hi": 3,
                "centre": 2,
            }
            for h in range(13)
        ]
    ),
}


@pytest.mark.parametrize("case", sorted(INVALID))
def test_an_invalid_source_is_never_written(case: str, tmp_path: Path) -> None:
    s = source()
    INVALID[case](s)
    fc = {"x": 1}
    assert nb.attach(fc, NOW, flags_js=FLAG_ON, source_path=write(tmp_path, s)) is fc


def test_a_broken_source_file_never_raises(tmp_path: Path) -> None:
    p = tmp_path / nb.SOURCE_NAME
    p.write_text("{not json", encoding="utf-8")
    fc = {"x": 1}
    assert nb.attach(fc, NOW, flags_js=FLAG_ON, source_path=p) is fc
    p.write_text("[]", encoding="utf-8")
    assert nb.attach(fc, NOW, flags_js=FLAG_ON, source_path=p) is fc


# --- the page agrees --------------------------------------------------------------------------------


def test_constants_mirror_app_js() -> None:
    js = (ROOT / "app.js").read_text(encoding="utf-8")

    def const(name: str) -> str:
        m = re.search(rf"const {name} = ([^;]+);", js)
        assert m, name
        return m.group(1).strip()

    assert const("NARROWING_MAX_AGE_MS") == "3 * 60 * 60 * 1000"
    assert nb.MAX_AGE.total_seconds() == 3 * 60 * 60
    assert const("NARROWING_FUTURE_SKEW_MS") == "5 * 60 * 1000"
    assert nb.FUTURE_SKEW.total_seconds() == 5 * 60
    assert float(const("NARROWING_MAX_HORIZON_H")) == nb.MAX_HORIZON_H
    assert float(const("NARROWING_HOURS_TOLERANCE_H")) == nb.HOURS_TOLERANCE_H
    assert json.loads(const("NARROWING_BANDS")) == list(nb.BANDS)
    assert json.loads(const("NARROWING_UNIT")) == nb.UNIT
    assert "block.slots.length > 12" in js and nb.MAX_SLOTS == 12


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_real_page_validator_agrees_with_the_python_one(tmp_path: Path) -> None:
    good = nb.build(source(), NOW)
    empty = nb.build(source(slots=[]), NOW)
    assert good is not None and empty is not None
    # Python-side rejects, built by hand from a good block (build() would refuse to produce them).
    bad = []
    for mutate in (
        lambda b: b["slots"][-1].update(lo=b["slots"][-1]["hi"] + 1),
        lambda b: b.update(unit="rs_per_10g"),
        lambda b: b.update(issued_at="2026-12-21T01:00:00Z"),
        lambda b: b.pop("live_record"),
        lambda b: b["slots"][0].update(hours_to_fix=b["slots"][0]["hours_to_fix"] + 0.5),
    ):
        b = json.loads(json.dumps(good))
        mutate(b)
        bad.append(b)
    blocks = [good, empty, *bad]
    expected = ["valid" if nb.is_valid(b, NOW) else "invalid" for b in blocks]
    assert expected == ["valid", "valid"] + ["invalid"] * len(bad)
    f = tmp_path / "blocks.json"
    f.write_text(json.dumps(blocks), encoding="utf-8")
    out = subprocess.run(
        [
            "node",
            str(ROOT / "tests/helpers/narrowing_validate_cli.js"),
            str(f),
            str(int(NOW.timestamp() * 1000)),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.split()
    assert out == expected


# --- wiring -----------------------------------------------------------------------------------------


def test_inference_attaches_the_block_just_before_writing_forecast_json() -> None:
    src = (ROOT / "ml" / "inference.py").read_text(encoding="utf-8")
    assert "from ml.narrowing_block import attach as attach_narrowing" in src
    call = src.index("result = attach_narrowing(result, predicted_at)")
    write_at = src.index('(DATA_DIR / "forecast.json").write_text(json.dumps(result', call)
    assert 0 < write_at - call < 600


# That the producer never names or reads the ADR 082 shadow is enforced by the existing effect guard
# (tests/test_adr082_effect_guard.py): ml/narrowing_block.py is not on its allow-list. A second copy of
# that check here would itself have to name the shadow, which the guard rightly refuses.
