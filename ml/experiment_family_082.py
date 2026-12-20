"""ADR 082: the frozen registration of the forward shadow of P4, E3c and R4c.

Nothing outside ml/shadow_082.py (the shadow writer), its tests and the offline look tooling imports this module.
It carries the parameters the shadow reads, the promotion rules, and their SHA-256, so none of them can move
after the first forward entry exists. ADR 080 (hash 6c0f70fa...) and ADR 081 (hash 6222db29...) stay frozen
and are not amended: the forecasts here are ADR 081's P4 and the band definitions of ADR 081 with one
registered constant k for R4c (ADR 081's R4 over-covered at 83.4%, Wilson [0.802, 0.861]).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2026-12-14T18:00:00Z"

RULE: dict[str, Any] = {
    "adr": "082",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "motivation": "ADR 081 (hash 6222db29..., results in docs/analysis/ADR081_RESULTS_2026-12.md): P4 beat P3 (Q1 p 0.016, n 110) "
    "and hold (Q2 p 7e-12) and R4 beat the live range (Q3 p 5e-10) and E3 centred on P4 (Q4 p 0.0084), all rejected by BH at q 0.05. "
    "R4 failed the Wilson gate by over-covering (83.4%, [0.802, 0.861]). Backtests are not live evidence; this ADR registers the forward test.",
    "challengers": {
        "P4": "ADR 081 P4: ln pF_hat = ln pL + beta x W_pre; the centre of both bands",
        "E3c": "ADR 081 E3_centered_P4: half-width q_E x sigma x sqrt(hours to fix), centred on P4",
        "R4c": "ADR 081 R4 half-width multiplied by the constant k: k x q_R x sqrt(sigma^2 x hours + s_R^2), centred on P4",
        "pair": "P4 centre with the E3c band (and, separately, the R4c band) is the forward challenger to the live P3 point and live band",
    },
    "params": {
        "issues": {
            "AM": [[-1, 22, 15], [0, 1, 0], [0, 3, 30], [0, 5, 30]],
            "PM": [[-1, 22, 15], [0, 6, 30], [0, 8, 30], [0, 10, 30]],
        },
        "buckets": [
            ["[1,3]", 1.0, 3.0],
            ["(3,6]", 3.0, 6.0],
            ["(6,10]", 6.0, 10.0],
            ["(10,14]", 10.0, 14.0],
        ],
        "max_hours": 14.0,
        "max_stale_h": 3.0,
        "hl_slow": 240,
        "hl_fast": 72,
        "gvz_hourly": "GVZ/100/sqrt(252)/sqrt(23); GVZ of date d known at d 22:00Z",
        "beta_window": 120,
        "beta_min": 40,
        "beta_max": 1.5,
        "conf_window": 60,
        "conf_min": 20,
        "sr_half_life": 10,
        "min_sr_fixes": 3,
        "nominal": 0.8,
        "k_r4c": {"AM": 1.0982650407204064, "PM": 0.9359342026364773},
        "slot_lateness_minutes": 90,
    },
    "k_r4c_provenance": "CI run 49213971194 on 7dac0c37..ab317461 (scripts/analysis_r4c_scale.py, branch feat/adr082-registration), 2026-12-14: k is the 80% rank quantile of abs(e)/w_R4 per target-fix kind over every ADR 081 scored origin whose target fix was published before 2026-12-14 (AM 816 origins / 229 fixes, PM 851 / 231); pooled k would be 1.0209 (bootstrap by fix 0.943-1.078) and leaves PM at 83.5% and AM at 76.5% (R4 itself: PM 82.8%, AM 75.7%); k_PM bootstrap 0.875-1.019, k_AM 1.012-1.205",
    "entries": {
        "rule": "an entry for issue slot S (ADR 081's issue times, calendar-relative to the target fix day) is created by the first run within "
        "slot_lateness_minutes after S, only if the target fix is still unpublished at that run, from inputs known at S; the shadow history is "
        "rebuilt from the IBJA record and hourly bars on every run (the log is never an input to a later entry); an entry whose target fix "
        "is not published within 5 days is void (a holiday), counted and excluded",
        "data": "IBJA fixes (decrypted on CI only; the record is encrypted, ADR 060); hourly GC=F x USDINR=X bars of data/macro_intraday.parquet (last 60 days) "
        "with the ADR 081 validity rules (3 h staleness, 14 h cap, embargo); ^GVZ daily closes",
        "runtime_leak_guard": "every input's known_at is checked against the slot time (an input known exactly at S counts as known, as in ADR 081)",
        "isolation": "the shadow writes only its own encrypted file, never forecast.json, and nothing scores it before its look",
    },
    "pairing": {
        "unit": "one target PM fix with at least one entry and a live P3 fold (the ADR 081 Q1/Q3 sample); entries of one target fix are averaged within the fix",
        "paired_forward_day": "a target PM fix with registered_from <= its slot times, at least one entry, and a published live fold",
    },
    "promotion": {
        "P4": "rule v7 (ADR 072) against P3 on MAE of the next-fix forecast at the after-close issue, on forward days only; at least 20 real days "
        "(rule v7's own minimum); no change to v7",
        "bands": "ADR 079 as amended (point 3 and amendment 1), for E3c and R4c separately, on forward paired days only: coverage in [0.72, 0.88]; "
        "the Wilson 95% interval of the hit rate contains 0.80; mean width at most 1.10x the live band's on the same days; mean Winkler "
        "(alpha 0.2 on ln pF) strictly lower; at least 15 paired forward days",
        "multiplicity": "two bands are looked at once, so a band is promoted only if it passes on its own at the criteria above AND its Winkler "
        "comparison with the live band has a one-sided Diebold-Mariano (ADR 081 test spec) p-value below 0.025 (Bonferroni over the 2 bands); "
        "if both pass, the one with the lower mean Winkler is chosen, never both",
        "demotion": "from day one after any promotion: rolling 30-day coverage outside [0.60, 0.95] or mean width above 1.25x the replaced band's "
        "restores the replaced band or point automatically (ADR 079 point 4)",
        "gvz": "^GVZ becomes a live input only if a band built on it (E3c or R4c) is promoted; until then it is read by the shadow only",
        "live": "nothing goes live without a verifier and GG's decision on the product wording",
    },
    "look": {
        "who": "nobody scores forward entries before the look; tests/test_adr082_effect_guard.py pins that no module reads the record",
        "earliest": "the first UTC day on which both counts are met: 15 paired forward days for a band, 20 real days for P4 (rule v7)",
        "once": "one look per challenger; a failing look is final until a new registration",
    },
    "no_changes": "no number here changes after the first forward entry exists; later work needs a dated amendment made before the data it could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "ebe26ed3c7f272f09c8b4f7a963a65ee7ab818fa848e68ccb7fe53a127efa682"


# ── Interpretation 1 (GG's decision, 2026-12-20, before any look) ────────────────────────────────────
# RULE above is NOT changed: its hash is stored in the encrypted shadow record and checked on every
# load (ml/shadow_082.py load_record), so a new RULE hash would stop the shadow. The two points ADR 079's
# one-band-per-day wording leaves open for ADR 082's several entries per fix are fixed here, with their
# own hash, before anybody has scored an entry (the effect guard pins that nothing reads the record).
INTERPRETATION_1: dict[str, Any] = {
    "adr": "082",
    "interpretation": 1,
    "decided": "2026-12-20",
    "decided_by": "GG",
    "made_before_any_look": True,
    "applies_to": "RULE['promotion']['bands'] (E3c and R4c); RULE itself is unchanged (hash ebe26ed3...)",
    "paired_entries": "the logged non-void entries whose target is a paired PM fix (RULE pairing: a PM fix "
    "with at least one entry and a live P3 fold); AM-target entries have no live band and are not in the "
    "band test",
    "coverage": "the mean, over all paired entries, of the entry's hit (target fix inside the entry's band, "
    "ends inclusive); its Wilson 95% interval uses n = the number of distinct target fixes (entries of one "
    "fix are not independent) and k = coverage x n",
    "width": "compared on ALL paired entries at the same issue slots (what the narrowing card shows): the mean "
    "band width over the paired entries against the mean width of the live band in effect at each entry's "
    "issue slot, which is the live P3 fold's band for that target (one per target, unchanged across slots), "
    "both in ln-price units as ADR 081 measured them; the promotion test is that ratio <= 1.10",
    "width_after_close_only": "reported alongside, informational only: the same ratio on the after-close "
    "entries only (PM slot 0, 22:15 the day before)",
    "unchanged": "15 paired forward days; coverage in [0.72, 0.88]; Wilson interval contains 0.80; the "
    "Winkler criteria and the Diebold-Mariano multiplicity rule; P4's rule v7 test; demotion",
}


def interpretation_hash(interp: dict[str, Any] | None = None) -> str:
    blob = json.dumps(
        INTERPRETATION_1 if interp is None else interp, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


INTERPRETATION_1_SHA256 = "ffb9bb89b1dcddc0c0580c606535b8b289817b4c1adc01bc69d0818c4b835a20"
