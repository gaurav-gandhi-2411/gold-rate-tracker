"""ADR 086: the frozen registration of the shop-price estimate shadowed at the moments the Tanishq reading is stale.

Nothing outside ml/shadow_086.py (the writer), its tests and the offline look tooling imports this module.
It carries every parameter the writer reads and the text of the tests, the success gate, the display rule
and the demotion rule, with their SHA-256, so none of them can move after the first forward entry exists.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2026-12-21T00:00:00Z"

TANISHQ_LIVE_SOURCE = "https://www.tanishq.co.in/gold-rate.html?lang=en_IN"

RULE: dict[str, Any] = {
    "adr": "086",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "motivation": "When the laptop is off the Tanishq reading goes stale for hours or days and the page shows the last "
    "reading with its age. ADR 062 registered the right frame for that moment and its shadow was never wired. This ADR "
    "shadows an estimate from the latest IBJA fix and a markup learned from past Tanishq/IBJA pairs, against the last "
    "reading. It changes nothing a user sees unless its success gate passes.",
    "params": {
        "frame": "ADR 062's: run moment R (now, no back-dating); an input is known only if its known-at is strictly "
        "before R; stale iff R minus the last reading's timestamp is over stale_threshold_h",
        "stale_threshold_h": 8,
        "target_max_wait_h": 72,
        "readings": {
            "sources": [TANISHQ_LIVE_SOURCE, "repository_dispatch"],
            "known_at": "the reading's own timestamp",
            "excluded": "every other source tag: the history backfill rows (stamped 06:30 UTC of a day, written "
            "later), IBJA-calibrated rows and anything else; they are neither a last reading, a target nor a pair member",
            "value": "the 22K rate in Rs/g",
        },
        "ibja": {
            "publish_utc": {"AM": [6, 30], "PM": [11, 30]},
            "known_at": "the value date at the publish time; the value is the 22K rate in Rs/g (916 rate / 10 g)",
            "latest_fix": "the latest AM or PM fix whose publish time is strictly before R",
        },
        "markup": {
            "form": "k = exp(EWMA of ln(T / I_same) over past pairs (one per fix), newest weight 1, weight halves every "
            "half_life_pairs pairs (fixes) back, normalised by the sum of weights)",
            "pair": "one pair per fix I_same: the FIRST reading T stamped at least pair_min_minutes_after_fix minutes "
            "after the fix was published and before the next fix of that same UTC day was published (no next fix that "
            "day: before the end of the day); later readings in the same window are not pairs; only readings stamped "
            "strictly before R",
            "half_life_pairs": 10,
            "min_pairs": 10,
            "pair_min_minutes_after_fix": 30,
            "fewer_pairs": "no estimate and no scored entry; a stub entry with skip 'pairs_lt_min' is stored and counted",
        },
        "bars": {
            "tickers": {"gold_usd": "GC=F", "usd_inr": "INR=X"},
            "interval": "1h",
            "fetch_period": "7d",
            "max_stale_minutes": 180,
            "bar_known_at": "bar start + 60 minutes; the usable bar at t is the last one with end <= t",
            "g": "gold_usd x usd_inr for a bar start present in both tickers; no fill of any kind",
            "missing": "if the bar at R or the bar at the fix's publish time is missing (none, or older than "
            "max_stale_minutes at that time, or the fetch failed) M1 = M0 for that entry and the entry says so",
        },
        "beta": 0.5,
        "estimates": {
            "B1": "the last reading before R (the baseline)",
            "M0": "I x k",
            "M1": "I x (G(R) / G(fix)) ** beta x k",
        },
        "loss": "absolute error in Rs/g against the target reading Y",
        "target": "the first reading stamped strictly after R, unscored if more than target_max_wait_h later "
        "('no_target_72h')",
        "episode": "all scored entries sharing a target; its loss is the mean absolute error over its entries; episodes "
        "are ordered by target time",
        "tests": {
            "H1": "M1 vs B1",
            "H2": "M0 vs B1",
            "method": "one-sided paired HAC Diebold-Mariano on episode losses, lag 1 (ml.direction.evaluate_reframed."
            "diebold_mariano_test, horizon 2, alternative 'less'), as ADR 062",
            "bonferroni_alpha": 0.025,
            "m1_flag_handling": "entries with m1_flag 'fetch_failed' are excluded from H1 (M1 vs B1) and kept in H2 "
            "(M0 vs B1); entries flagged 'no_bar_at_run' or 'no_bar_at_fix' stay in both (M1 = M0 there is the "
            "estimator as defined)",
        },
        "success_gate": {
            "min_episodes": 30,
            "pass": "n >= min_episodes and H1 or H2 significant under Bonferroni (0.05 / 2); if both pass, the lower "
            "MAE is chosen, never both",
            "hard_read_date": "2027-04-30",
            "fewer_by_hard_read_date": "INCONCLUSIVE",
        },
        "descriptive": {
            "buckets_h": "hours since the last reading: over 8 up to 12, over 12 up to 24, over 24 up to 48, over 48; "
            "MAE of B1, M0, M1 and n per bucket",
            "band": "estimate x exp(+-q), q the rank quantile (ceil(band_quantile (n+1))-th smallest) of "
            "|ln(T / estimate)| over the last band_window scored-able past entries of that estimate whose target was "
            "stamped before R; none with fewer than band_min",
            "band_quantile": 0.8,
            "band_window": 40,
            "band_min": 20,
            "hit_rate": "the share of scored entries whose target lies inside the band, per estimate",
        },
        "skip_reasons": ["no_reading", "no_fix", "pairs_lt_min"],
        "m1_flags": ["ok", "no_bar_at_run", "no_bar_at_fix", "fetch_failed"],
    },
    "entries": {
        "rule": "one run every 2 hours at :50 UTC (and manual start); the entry is keyed by R floored to the minute and "
        "a second run in the same minute adds nothing; inputs are only those known strictly before R; an entry is "
        "never recomputed; targets of earlier entries are resolved on every run (the first reading stamped strictly "
        "after the entry's R, else 'no_target_72h' once target_max_wait_h has passed); fresh runs store a minimal entry "
        "(time, last reading time, age) and are never scored",
        "isolation": "the record is written to its own encrypted file on the shadow-data branch; nothing a user sees "
        "reads it",
        "logs": "counts only; no price is printed",
    },
    "kalman": "ADR 062's Kalman nowcast is run by its own frozen script (scripts/run_kalman_shadow.py) at the same moments "
    "and keeps ADR 062's own gate and read rule, unchanged; this rule does not touch it",
    "record": "data/adr086_shadow.json (encrypted, ADR 060; kept on the shadow-data branch, never on master)",
    "display_if_pass": "whenever the real reading is older than stale_threshold_h the page shows the chosen estimate, "
    "labelled as an estimate, with its measured error (the read's MAE and n) and the age of the last real reading; the "
    "real reading returns the moment a fresh one exists",
    "demotion": "rolling 30 episodes' MAE of the shown estimate above B1's on the same episodes restores the "
    "last-reading display automatically",
    "no_changes": "no number here changes after the first forward entry exists; later work needs a dated amendment "
    "made before the data it could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "5295913d37a29723c6d840a544bb392b02121d508ba477c248dea9212705a7e3"
