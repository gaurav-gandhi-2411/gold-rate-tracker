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


# ── Interpretation 2 (GG's decision "A2b", 2026-12-20, before any look) ──────────────────────────────
# GG's two answers, word for word, then the points CC had to fix to make them computable, each marked
# as CC's reading so GG can correct it by a later interpretation before the look it affects. RULE and
# INTERPRETATION_1 are unchanged.
INTERPRETATION_2: dict[str, Any] = {
    "adr": "082",
    "interpretation": 2,
    "decided": "2026-12-20",
    "decided_by": "GG",
    "made_before_any_look": True,
    "applies_to": "RULE['promotion']['multiplicity'] (the band look's significance test) and "
    "RULE['promotion']['P4'] (replaced); RULE (hash ebe26ed3...) and Interpretation 1 (ffb9bb89...) "
    "are unchanged",
    "gg_band_significance": "Significance at the 15-day band look: use the Harvey-Leybourne-Newbold "
    "small-sample corrected Diebold-Mariano test, one-sided, compared against Student-t with n-1 "
    "degrees of freedom, n = distinct target fixes; the existing Bonferroni over 2 bands stays.",
    "gg_p4": "P4 promotion: P4 replaces only the point forecast. Per window, compare its absolute error "
    "with the model live in that window (P3 after the US close; hourly beta 0.5 in the two daytime "
    "windows) using the same HLN-corrected DM, one-sided, Benjamini-Hochberg across the windows, minimum "
    "20 forward days per window. The range comes from whichever band passes its own test (or the current "
    "band); direction is P4's forecast vs the latest official rate. Same demotion protections from day one.",
    "dm": "CC's reading (GG's option 1a as put in docs/FOR_GG.md): the ADR 081 test spec with no "
    "minimum n. d = the per-target-fix mean of loss(live) - loss(challenger), so n = distinct target "
    "fixes; Newey-West (Bartlett) long-run variance with lag floor(4 (n/100)^(2/9)) (2 at n = 15); the "
    "HLN factor sqrt((n + 1 - 2h + h(h-1)/n) / n) with h = 1; p from Student t with n - 1 df; one-sided "
    "(the challenger better); an undefined statistic (n < 3, zero variance) fails",
    "band_threshold": "p < 0.025 per band (0.05 one-sided, Bonferroni over E3c and R4c)",
    "p4_windows": "CC's reading: an entry belongs to the ml.nextfix window that holds at its issue slot, "
    "given the latest fix published by then (ml.nextfix_intraday._window): after_morning_rate when "
    "that fix is an AM fix; after_us_close when it is a PM fix and the slot is at or after 22:15Z of "
    "that PM fix's day; after_afternoon_rate otherwise. The fix's kind is read from the entry's "
    "last_fix_at, whose clock is the publish time (06:30Z AM, 11:30Z PM, ml.nextfix). An "
    "after_morning_rate entry counts only when that AM fix is the target day's own; an earlier day's "
    "AM fix (its PM missing) has no live forecast of this target",
    "p4_comparators": "after_us_close: P3's live (not retro) fold for the same target PM fix, point "
    "ln pm0 + ret; after_morning_rate: the hourly model, ln last_fix + 0.5 x w_pre, which equals "
    "ml.nextfix_intraday.forecast_at's beta 0.5 forecast at the slot (same bar series, same base fix, same "
    "last-bar-at-or-before rule; the shadow's 3 h staleness cap is inside the hourly model's 6 h); "
    "P4: ln last_fix + centre_logret",
    "p4_loss": "absolute error in ln-price units (ln target - forecast), as ADR 081; entries of one target "
    "fix are averaged within the fix (RULE pairing)",
    "p4_not_testable": "CC's reading: AM-target entries are never in a window whose live model forecasts "
    "the AM fix (all AM issue slots are at or after 22:15Z, inside after_us_close, where P3 forecasts the "
    "next PM fix), and no ADR 082 issue slot falls in after_afternoon_rate (from the PM fix to 22:15Z). "
    "So P4 is tested in two windows, after_us_close and after_morning_rate, and cannot be promoted in "
    "after_afternoon_rate on this registration",
    "p4_decision": "per tested window: at least 20 distinct paired target fixes; BH at q = 0.05 (ADR 081's "
    "level) over the tested windows' one-sided p-values; P4 is promoted in each window BH rejects, as "
    "the point forecast only",
    "p4_look_timing": "one look, on the first day every tested window has 20 paired fixes, counted before "
    "any price is read; a failing look is final (RULE look.once)",
    "p4_live": "range from whichever band passes its own test, else the current band, re-centred on P4; "
    "direction = sign(P4 forecast - latest official fix); the demotion protections of the window's "
    "current live model (ADR 068 rules, ADR 075 live-only error check, sticky state) apply to P4 from "
    "its first live day, on its own live record; nothing goes live without a verifier and GG's decision",
}

INTERPRETATION_2_SHA256 = "1aa9c560ad475251c6641b9de9485aec80b0e355b79b35af37a260c3de4e1c5a"


# ── Interpretation 5 (GG's decision "1a 2b", 2026-12-31, before any look) ─────────────────────────────
# Interpretations 3 and 4 are frozen where they are used (ml/band_monitor.py, ml/adr082_live.py).
INTERPRETATION_5: dict[str, Any] = {
    "adr": "082",
    "interpretation": 5,
    "decided": "2026-12-31",
    "decided_by": "GG",
    "made_before_any_look": True,
    "applies_to": "P4 in the window after_morning_rate, which ADR 087 (hash 50ac3d31...) also judges; RULE (hash "
    "ebe26ed3...) and Interpretations 1 to 4 are unchanged, and so is ADR 087's rule",
    "gg": "After-morning window: GG's later rule (ADR 082 Interpretation 2) alone decides - record it as a dated "
    "interpretation with its own hash before any P4 data is read; the other registered test for that window is "
    "reported for information only and cannot promote. After-afternoon window: no new test now; revisit after the "
    "January looks.",
    "after_morning_rate": "Interpretation 2's one look decides alone: a pass promotes P4 there, a failing look is "
    "final, and no later result of ADR 087 reopens it",
    "adr_087": "reported for information only, never a reason to promote. CC's reading: it is computed at the "
    "earliest together with or after Interpretation 2's P4 look, from the same record, so it cannot show that look's "
    "result early",
    "after_afternoon_rate": "P4 stays untested and cannot be promoted; no test is registered now, and the question "
    "comes back after the January 2027 looks",
}

INTERPRETATION_5_SHA256 = "f1d6b0f41679c1f9930b6e4ee7a519fd7d73aef0ceed76e6dedc68c4c3037ce2"


# ── Interpretation 6 (GG's decisions of 2027-01-01 and 2027-01-02, before any P4 entry was read) ──────
INTERPRETATION_6: dict[str, Any] = {
    "adr": "082",
    "interpretation": 6,
    "decided": "2027-01-02",
    "decided_by": "GG",
    "made_before_any_look": True,
    "applies_to": "when and where P4 is tested and the p-value it needs; it replaces the one look at 20 days of "
    "Interpretation 2, and the morning window's part of Interpretations 2 and 5. RULE (hash ebe26ed3...) and "
    "Interpretations 1 to 5 are otherwise unchanged",
    "gg_2027_01_01": "P4 LOOK: replace the single look with a group-sequential design, recorded as a dated interpretation in ADR 082 with its own hash BEFORE any P4 data is read (this supersedes the 60-day interpretation in #5513 - amend it there if it has not merged, otherwise a follow-up PR). Looks at 60, 100 and 150 forward days per window. Overall one-sided alpha unchanged, spent with an O'Brien-Fleming-type spending function (state the exact function and the three boundaries). A pass at any look is final. A fail is final only at the 150-day look. No futility stop. Test (HLN-corrected DM, one-sided), BH across windows and the demotion protections do not change. State exactly how BH combines with the sequential boundaries, and be conservative where there is a choice. Simulate on pre-14-December data only: overall false-pass rate (must not exceed the nominal level), power at the backtest effect size, and the chance of passing at each look. If the false-pass rate exceeds nominal, stop and report instead of merging.",
    "gg_2027_01_02": "P4 LOOKS - STRICT, SINGLE WINDOW IF IT HOLDS. Before any P4 data is read: a. Compute the strict boundaries (same spending function, same lag-1 treatment) for a family of ONE window: after the US close only. Run the same resampled and stress cases, 40,000 paths. b. If the worst false-pass rate is at or under 5% in every case: adopt it. The after-morning P4 shadow continues as a descriptive record only and can never be promoted by this test; say so in the ADR. c. If it exceeds 5% in any case: adopt the two-window strict set you recommended, unchanged. d. Record as Interpretation 6 with a new hash, rewrite #5513's description (it still shows the old boundaries), and merge when green. The 20-day look must be impossible from the moment this merges; confirm with the look job's own output.",
    "window": "after_us_close, against P3: a family of one",
    "after_morning_rate": "P4's entries go on as a descriptive record. No look tests them, and nothing registered can "
    "promote P4 there: ADR 087's result is for information only (Interpretation 5)",
    "looks": [60, 100, 150],
    "look_day": "the first target day by which the window has that many distinct paired target fixes; later entries are "
    "left out",
    "spending": "one-sided, Lan-DeMets O'Brien-Fleming type: alpha(t) = 2 (1 - Phi(z(1 - alpha/2) / sqrt(t))), "
    "t = paired days / 150, alpha = 0.05",
    "boundaries": {"60": 0.00022, "100": 0.00673, "150": 0.02901},
    "boundaries_solved_for": "the law the test statistic has on 60, 100 and 150 normal days that depend on the day "
    "before by 0.302, the upper end of the 95% interval measured after the US close (run 53181666109); rounded down",
    "benjamini_hochberg": "over one window it has one level, 0.05: P4 passes if its p-value is at or below the look's "
    "boundary",
    "undefined": "an undefined p-value does not pass",
    "final": "a pass at any look is final and there is no later look; without a pass by the 150-day look P4 has failed, "
    "finally; no stop for futility, and a look that does not pass changes nothing",
    "adopt_condition": "fixed before the simulation ran: with no edge, at most 5% of 40,000 paths may pass over the "
    "three looks in every case, with no tolerance. Cases: resampled days in blocks of 1, 2, 4 and 8, real days with "
    "random signs, normal days, and normal days that depend on the day before, as measured and at the upper end",
    "unchanged": "the one-sided HLN-corrected Diebold-Mariano test, the overall 0.05, the comparator P3, the band look "
    "(15 days) and every demotion protection",
}

INTERPRETATION_6_SHA256 = "a2dcef2d37dd37d39809845a7af19291812432e48d825dc89dd99803b42945ec"
