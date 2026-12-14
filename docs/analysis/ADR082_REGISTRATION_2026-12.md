# ADR 082 registration: what was built, and the proof the live forecast is unchanged

Registered 2026-12-14 (rule hash `ebe26ed3c7f272f09c8b4f7a963a65ee7ab818fa848e68ccb7fe53a127efa682`, `ml/experiment_family_082.py`;
`registered_from` 2026-12-14T18:00:00Z). Text and decisions: `docs/adr/082-forward-shadow-of-p4-and-premium-aware-bands.md`.

## Calibration of the R4c constants (analysis only, before registration)

CI run 49213971194, `scripts/analysis_r4c_scale.py` on commit `ab317461` (branch `feat/adr082-registration`), data through the target fix of
2026-12-11 11:30Z. 1,667 scored ADR 081 origins, 460 target fixes.

| Slice | origins | R4 hit rate | k (80% rank quantile of abs(e)/w_R4) | bootstrap 95% by fix |
|---|---|---|---|---|
| all (pooled) | 1,667 | 79.5% in the earlier run 49213612329 (1,645 origins); not in this run's summary | 1.0209 | 0.943 to 1.078 |
| PM targets | 851 | 82.8% | 0.9359 | 0.875 to 1.019 |
| AM targets | 816 | 75.7% | 1.0983 | 1.012 to 1.205 |

Reading: the ADR 081 over-coverage (83.4%) is a PM-target effect; AM targets under-cover by about as much. The pooled hit rate is already about 80%, so a
pooled constant would change nothing. The two per-kind constants are registered because the judged sample is PM targets. The PM interval
contains 1.0, so k_PM may be doing nothing; this is stated in the ADR. Run 49213612329 (the first calibration run) differs from 49213971194 only in 22
more origins: Yahoo's hourly bars were extended and revised between the two runs (`last_bar_utc` 12-14 04:00 vs earlier), which is why the second run's
numbers are the registered ones.

## The live forecast is unchanged

1. **No write path.** `ml/shadow_082.py` imports `ml.nextfix` and `ml.nextfix_intraday` only for their read helpers (the IBJA fix list, the bar loader) and
   `ml.leak_guard`; it never imports `ml.inference` or the calibration, and its source contains none of the names of the live files (`tests/test_adr082_effect_guard.py::test_the_writer_never_touches_the_live_forecast_or_the_page`).
2. **Isolation test.** `tests/test_shadow_082.py::test_a_full_run_writes_only_its_own_file_and_leaves_the_live_files_untouched` runs the real `run()` on a data
   directory holding sentinel `forecast.json` and `prices.json`: the only new file is `adr082_shadow.json` and both sentinels are byte-identical.
3. **Non-blocking step.** The workflow step is `continue-on-error: true` with a 5 minute timeout and sits after the live forecast steps; the guard test pins it.
   A crash of the shadow cannot fail `check-price` or change what the later steps commit.
4. **Real-run check after merge.** The first `check-price` run after the merge must show
   `ADR 082 shadow:` lines in its log, `data/adr082_shadow.json` absent from the committed paths (it is gitignored; only `data/encrypted/data/adr082_shadow.json.enc`
   and its manifest are added), and a `forecast.json` produced by the unchanged steps.

   **Recorded 2026-12-14 (VERIFIED, run 49299052469, triggered by the merge push; merge commit 34e76881 at 13:37:22Z, before `registered_from` 18:00Z):**
   - The step "ADR 082 forward shadow" ran and logged `ADR 082 shadow: 0 entries (0 unresolved), skipped {}`. Zero is correct: no issue slot after `registered_from` had happened. The step logged no error.
   - "Re-encrypt raw data files (ADR 060)" listed `data/adr082_shadow.json` and logged `encrypted`. `git add data/adr082_shadow.json` was refused as ignored. The bot commit (f80bbcd1, squashed to master as 58ad1ea7) created only `data/encrypted/data/adr082_shadow.json.enc` and `.sha256.json`; `git ls-tree` on master lists those two and no plaintext `adr082_shadow.json`. The run has 0 artifacts (`gh api .../runs/49299052469/artifacts`).
   - `prices.json` is not in the run's commit, so it is byte-identical to the run before.
   - `forecast.json` is not byte-identical to the previous run, which cannot be expected (new data every run). Compared field by field with the previous commit (58ad1ea7 against its parent): 8 leaf fields changed (`predicted_at`, `driver_context.computed_at`, and six `chronos_companion` fields), none added, none removed; `headline`, `next_fix` and `predicted_22k` are unchanged. A pre-merge run (2ba4d868) changed 60 fields, so a small change set is not specific to the shadow. This is consistent with a shadow that writes only its own file; the isolation test in item 2 is the proof, and this comparison is a check that nothing new appeared. It is not a byte-identity proof.
   - **Not yet observed:** entries at a real issue slot (P4, E3c and R4c), and the leak guard passing on them. The first slot after registration is 22:15Z on 12-14; a follow-up entry below records the first run after it.

## Not scored

Nothing reads the record before the look; the first look is not before about 2027-01-04 (see the ADR, Consequences).
