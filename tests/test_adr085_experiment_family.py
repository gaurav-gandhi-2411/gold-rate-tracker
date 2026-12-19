"""ADR 085: the registration is frozen with a hash and its parameters equal the values in the ADR text."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
from ml import experiment_family_085 as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "085-issue-times-near-the-fix.md"
P = ef.RULE["params"]


def test_the_rule_hash_is_the_registered_one_and_is_the_last_line_of_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    last = ADR.read_text(encoding="utf-8").strip().splitlines()[-1]
    assert ef.RULE_SHA256 in last and "experiment_family_085.RULE" in last
    assert ef.RULE_SHA256 == "c6403bbd666a26291494940b49da30f94ee96fc725247b5c160693eeada07ff6"


def test_the_slots_are_the_adr_slots() -> None:
    text = " ".join(
        ADR.read_text(encoding="utf-8").split()
    )  # line breaks and indents do not matter
    assert "AM target 03:30, 04:00, 04:30, 05:00, 05:30, 06:00 UTC" in text
    assert "PM target 08:30, 09:00, 09:30, 10:00, 10:30, 11:00 UTC" in text
    am = [f"{h:02d}:{m:02d}" for h, m in P["slots_utc"]["AM"]]
    pm = [f"{h:02d}:{m:02d}" for h, m in P["slots_utc"]["PM"]]
    assert am == ["03:30", "04:00", "04:30", "05:00", "05:30", "06:00"]
    assert pm == ["08:30", "09:00", "09:30", "10:00", "10:30", "11:00"]
    assert P["minutes_to_fix"] == [180, 150, 120, 90, 60, 30]
    assert P["nominal_publish_utc"] == {"AM": [6, 30], "PM": [11, 30]}
    for kind, slots in P["slots_utc"].items():
        h, m = P["nominal_publish_utc"][kind]
        assert [h * 60 + m - (sh * 60 + sm) for sh, sm in slots] == P["minutes_to_fix"]


def test_the_other_parameters_are_the_adr_values() -> None:
    assert P["resolutions"]["fine"] == {"interval": "5m", "minutes": 5, "max_stale_minutes": 30}
    assert P["resolutions"]["hourly"] == {"interval": "1h", "minutes": 60, "max_stale_minutes": 180}
    assert P["tickers"] == {"gold_usd": "GC=F", "usd_inr": "INR=X"}
    assert P["beta"] == 0.5 and P["band_quantile"] == 0.8
    assert (P["band_window"], P["band_min"]) == (40, 20)
    assert (P["lookback_weekdays"], P["void_after_days"], P["finalize_after_days"]) == (7, 5, 3)
    assert ef.REGISTERED_FROM == "2026-12-21T00:00:00Z"
    assert set(P["skip_reasons"]) >= {"stale_fine", "stale_hourly", "no_last_fix"}
    text = " ".join(ADR.read_text(encoding="utf-8").split())
    assert (
        "ceil(0.8 (n+1))" in text and "last 40 resolved entries" in text and "at least 20" in text
    )
    assert "10,000 resamples, seed 42" in text
    assert "weekdays 13:10 UTC" in text and re.search(r"last 7 weekdays", text)


def test_the_measurement_and_no_promotion_text_is_registered() -> None:
    assert "10,000 resamples, seed 42" in ef.RULE["measurement"]
    assert "Wilson 95%" in ef.RULE["measurement"]
    assert "at least 20 resolved forward fixes" in ef.RULE["first_read"]
    assert "needs its own pre-registered rule" in ef.RULE["no_promotion"]
    assert "never on master" in ef.RULE["record"]


@pytest.mark.parametrize(
    "path, value",
    [
        (("params", "beta"), 1.0),
        (("params", "band_window"), 60),
        (("params", "band_min"), 10),
        (("params", "band_quantile"), 0.9),
        (("params", "lookback_weekdays"), 5),
        (("params", "finalize_after_days"), 1),
        (("params", "resolutions", "fine", "max_stale_minutes"), 60),
        (("params", "minutes_to_fix"), [180, 150, 120, 90, 60, 20]),
        (("registered_from",), "2026-12-01T00:00:00Z"),
        (("no_promotion",), "none"),
    ],
)
def test_changing_any_registered_value_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    changed = copy.deepcopy(ef.RULE)
    node = changed
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert ef.rule_hash(changed) != ef.RULE_SHA256
