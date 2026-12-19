"""ADR 085: the frozen registration of the forward measurement of error and range width by minutes to the fix.

Nothing outside ml/shadow_085.py (the writer), its tests and the offline look tooling imports this module.
It carries every parameter the writer reads and the text of the measurement, the first read and the
no-promotion rule, with their SHA-256, so none of them can move after the first forward entry exists.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2026-12-21T00:00:00Z"

RULE: dict[str, Any] = {
    "adr": "085",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "motivation": "ADR 082's issue slots stop 1 h before each fix and exist only when a check-price run lands near a slot; "
    "the live forecast in the two daytime windows is the hourly pass-through of ADR 083. How its error and a range sized "
    "by minutes to the fix shrink as the fix approaches has never been measured on real fixes. This ADR measures it; "
    "it changes nothing a user sees.",
    "params": {
        "slots_utc": {
            "AM": [[3, 30], [4, 0], [4, 30], [5, 0], [5, 30], [6, 0]],
            "PM": [[8, 30], [9, 0], [9, 30], [10, 0], [10, 30], [11, 0]],
        },
        "nominal_publish_utc": {"AM": [6, 30], "PM": [11, 30]},
        "minutes_to_fix": [180, 150, 120, 90, 60, 30],
        "tickers": {"gold_usd": "GC=F", "usd_inr": "INR=X"},
        "resolutions": {
            "fine": {"interval": "5m", "minutes": 5, "max_stale_minutes": 30},
            "hourly": {"interval": "1h", "minutes": 60, "max_stale_minutes": 180},
        },
        "bar_known_at": "bar start + interval; the usable bar at S is the last one with end <= S",
        "g": "gold_usd x usd_inr for a bar start present in both tickers; no fill of any kind",
        "last_fix": "the latest published fix before S from the IBJA record; a fix is known from its nominal publication time",
        "forecasts": {
            "H": "hold: the last fix",
            "L1": "last fix x (G(S) / G(fix)) ** BETA on hourly bars",
            "L5": "last fix x (G(S) / G(fix)) ** BETA on 5-minute bars",
        },
        "beta": 0.5,
        "band": "f x exp(+-q), q the rank quantile (ceil(band_quantile (n+1))-th smallest) of |ln(target / f)| over the "
        "last band_window resolved entries of the same forecast, fix kind and slot whose target was published before S",
        "band_quantile": 0.8,
        "band_window": 40,
        "band_min": 20,
        "lookback_weekdays": 7,
        "void_after_days": 5,
        "finalize_after_days": 3,
        "skip_reasons": ["stale_fine", "stale_hourly", "no_last_fix", "leak_guard"],
    },
    "entries": {
        "rule": "one run a day (weekdays 13:10 UTC, plus manual start) computes every slot of every target fix of the last "
        "lookback_weekdays weekdays that is not yet in the record, from bars fetched in that run whose end is at or "
        "before the slot, once the target fix is published; a target fix not published within void_after_days of its "
        "nominal publication is void (a holiday), counted and excluded; each entry records fetched_at and the bar ends used; an entry "
        "with a stale resolution or no last fix is provisional: it is recomputed on later runs while its slot is less than "
        "finalize_after_days old and final after that, so a transient bad fetch cannot fix a slot as stale; any other entry is final at once",
        "isolation": "the record is written to its own encrypted file on the shadow-data branch; nothing a user sees reads it",
        "logs": "counts only; no price is printed",
    },
    "record": "data/adr085_shadow.json (encrypted, ADR 060; kept on the shadow-data branch, never on master)",
    "measurement": "per fix kind and slot: n fixes; mean absolute error in Rs/g of H, L1, L5; the paired ratios "
    "MAE(L5)/MAE(L1) and MAE(L1)/MAE(H) with a 95% bootstrap CI over fixes (10,000 resamples, seed 42); for the L1 and "
    "L5 bands, mean width in Rs/g and the hit rate with a Wilson 95% interval; pooled over slots, the same by minutes to "
    "the fix; forward fixes only (published after registered_from)",
    "first_read": "when both fix kinds have at least 20 resolved forward fixes; afterwards weekly in docs/MODEL_STATUS.md "
    "(aggregates only)",
    "no_promotion": "nothing here promotes a forecast or a band: a minutes-to-fix range or 5-minute bars live needs its own "
    "pre-registered rule, written after the first read and frozen before the data it is judged on",
    "no_changes": "no number here changes after the first forward entry exists; later work needs a dated amendment made before the data it could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "c6403bbd666a26291494940b49da30f94ee96fc725247b5c160693eeada07ff6"
