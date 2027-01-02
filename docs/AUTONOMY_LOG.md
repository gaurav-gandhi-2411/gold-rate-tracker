# Autonomy log

Running log of the unattended run that started 2026-11-25 (GG away; report from this file when GG asks).
One entry per task per session. Status: DONE / IN PROGRESS / BLOCKED / WAITING ON DATE / SKIPPED.
Numbers are VERIFIED (measured in the session, source named) or INFERRED (reasoned).
Newest session first. Rules: `.claude/CLAUDE.md`; operating model and decision rules: the brief of 2026-11-25.

## Session 2026-12-27 18:00Z onward, GG merged #5205 and chose silver option A

- **Silver, #5213, for GG (replaces #5208, closed).** The page shows one rate, its date and its change from the rate published just before it. No chart and no public history until IBJA gives permission (ADR 059). No older rate appears in any text file version of the branch. The verifier first said NOT READY: yesterday's afternoon cell, left standing beside a fresh morning cell, would have been shown as today's. Fixed; second pass READY. Hindi: 16 of 16 strings pass the three-family check.
- **IBJA letter.** Drafted at the top of `docs/FOR_GG.md`, with where each address is from and how each statement was checked. Not sent.
- **Personal email in requests, #5214.** Two values carried it: `ml/ibja.py` and `ml/sources/polite_http.py` (GRT, Malabar). Both now give the project's public page. IBJA, GRT and Malabar each answered one live read. Verifier READY; its list of files the test did not search is now covered.
- **First look run, 52149084774: counts only, nothing written.** Bands 8 of 15; P4 7 after the US close and 8 in the morning, of 20. ADR 082 carries GG's midpoint decision. The daily summary had no pre-look line, because it spoke only of looks already taken; #5215 adds one line of day counts.
- **Counts.** Projected looks 01-05 and 01-13. W2 35 of 40 (run 52129339992). Hourly model: morning 5, afternoon 6 live days. ADR 085: 24 AM, 24 PM (run 51835024567). ADR 086: 7 fresh, 16 stale, 11 resolved (run 52119542574). Clean days: 5 of 14 in a row (run 52124076671). Worker healthy at 18:30Z.
- **Mistakes.**
  - The earlier silver tests said their rates were invented. Some were real. The new ones are invented.
  - A stray `python -` was typed twice with `/dev/null` as its input. It did nothing.
  - The first Hindi run stopped at its time limit, because another project was using the GPU. It was finished later.

## Session 2026-12-27 14:00Z onward, GG merged #5185 (old gold without a default, look day, silver)

- **Old-gold calculator, #5201: live.** No default deduction. The reader types their jeweller's own, and the cited figures are examples with their sources and dates. 66 of 66 live checks passed in headed Chrome, English and Hindi.
- **Look day, #5205, for GG before 01-05.** The dry run on synthetic records found that nobody could have taken the looks. The first version of the fix could not start on the runner either: its tests called the functions and never the command. The verifier found that; it is fixed and tested, and the second pass is READY. No shadow entry was read or scored.
- **Narrowing card.** GG accepts that the symmetric range gives away P4's midpoint. Recorded in ADR 082 (lands with #5205).
- **Silver, #5208, for GG.** IBJA silver 999, display only. The verifier found no way for it to change gold. It first said NOT READY because two wrong cells on one page could confirm each other; fixed, second pass READY. 15 Hindi strings, none flagged by more than one of three model families. Known limits: if IBJA corrects three of the four morning rates it lists, silver waits about four publishing days; and one silver problem shows only as an ageing date and a run warning.
- **Counts.** Bands 8/15, P4 7/20, entries AM 18 and PM 20, projected looks 01-05 and 01-13 (run 52123096878). W2 35 of 40 (run 52093905978). ADR 085: 24 AM, 24 PM (run 51835024567). ADR 086: 7 fresh, 16 stale, 11 resolved (run 52119542574). Clean days: 5 of 14 in a row (run 52124076671). Worker healthy at 14:48Z.
- **Mistakes.**
  - Both PRs failed lint once, because the new test files were not in the test-count baseline or the parquet check's list.
  - A stray `python -` and a heredoc into `cat` were typed; the hook blocked both and nothing ran.
  - Local judges were started while another project was using the same GPU. They were stopped and run again when it was free.

## Session 2026-12-27, GG merged #5144 and chose alert-only for the 30-day check

- **Merged 12-27 by CC (07:40Z): #5165, #5148, #5162, #5161, #5166, #5187.**
- **30-day check, #5165.** It alerts and can no longer demote. Verifier READY: 2,400 random histories, 575 crossed the 30-day limits and none was demoted. ADR 082 Interpretation 4 (hash `a6efa4f2...`). No shadow data was read.
- **Missing link found: #5185, for GG.** Nothing in production called the code that puts a passing band on the card. Verifier READY. The range is symmetric, so P4's value can be worked out from it to within about a rupee.
- **Bill checker, #5148: live.** Headed check on the live page, English and Hindi, 360/390/1280 px: all passed.
- **Offline after one visit, #5162: live.** `/` and `/hi/` both showed the online price (Rs 11,715) after going offline and reloading. A reader who leaves within about 2 seconds of the first load still has no stored price.
- **Dependabot, #5166.** The sweep no longer asks Dependabot for anything. First live run 52072239876 rebuilt #4998, #4999 and #5000 itself, and GitHub accepted the pushes. It listed #5001 for a person (already covered by #5161) and failed #4999 on purpose: two inline yfinance pins need a hand edit.
- **Old-gold calculator, #5187 (off) and #5188 (on).** The verifier said NOT READY twice, on wording and sources; both rounds are fixed. The 2 to 4% rests on one news report, and the page says so.
- **Counts.** Bands 8/15, P4 7/20, projected looks 01-05 and 01-13 (run 52072198876). W2 35 of 40. ADR 085: 24 AM, 24 PM (run 51835024567). ADR 086: 6 fresh, 16 stale (run 52070001857). Clean days: 4 of 14 in a row (run 51961586952). Worker healthy at 07:30Z. No real restart from #5155 in 18 runs since it merged.
- **Mistakes.**
  - One command chained a commit, a push, a branch switch and a merge, against GG's rule. It was blocked before anything ran.
  - Merges began at 06:02Z instead of 00:02Z: the wait timer ran on a computer that was probably asleep.
  - Resolving conflicts duplicated one line in `app.js`; the comparison with the reviewed commit caught it before the commit.

## Session 2026-12-26 15:20Z onward, GG answered A2c (Search Console verified, #4954 merged)

- **Merged 12-26 after the entry below: #5149, #4954 (by GG), #5152, #5155.** Ten that day, the cap.
- **Item 1, A2c: #5144 READY for GG.** Recorded as Interpretation 3 before any shadow data was read.
  - The band has its own anytime-valid monitor from 10 live days (`ml/band_monitor.py`): coverage e-process with threshold 150, or mean width above 1.25x the replaced band. Rule hash `52f15ffd...`.
  - Simulation run 51976580531 (10,000 paths, 180 live days, seed 42): worst wrongful demotion 4.7% against an allowance of 5%. The 30-day check alone wrongly demotes a working band in 25.5 to 51.4% of paths, so FOR_GG asks whether it should be alert-only.
- **Item 2, /hi/: live** (hreflang both ways, sitemap lists it). After a single visit it opened offline without a price, because the data was fetched before the worker took over. The English page had the same fault. Fix: DRAFT #5162, on top of #5148.
- **Item 3, bill checker: #5148.** GST from official texts, quoted in `docs/GST_ON_JEWELLERY.md` (lands with the PR). 34 Hindi strings, none contested by three model families. Verifier READY on the second pass.
- **Item 4, stuck data PRs: DONE, #5155.**
  - #4968 (12-21): the lint run got its jobs 46 min after it was created; the sync gave up at 30 min.
  - #5051 (12-23): the lint job's runner died and nothing re-ran it. The hourly sweep ran only 3 to 5 times a day.
  - Now a dead check is restarted once per head, and a merge starts the sweep when its schedule was dropped. The first real restart has not been seen yet.
- **Item 5.**
  - `zero_cells=0` in both 12-21 store-counts runs (50754917301, 50842453620).
  - Dependabot ignored the rebase request because `github-actions[bot]` posts it (from other projects' reports, not official docs). #4998 and #5000 have every required check green. #5001 and #4999 cannot pass, because workflow files pin the same versions; #5161 replaces #5001.
  - With no fix on 2027-01-01 the looks move to 01-06 (bands) and 01-14 (P4) (INFERRED).
- **Item 6.** Bands 8/15, P4 7/20. Hourly model: 5 live days (morning) and 6 (afternoon), so the 10-day look is not due. ADR 085: 24 AM and 24 PM entries. ADR 086: 3 fresh, 16 stale. W2: 35 of 40. Clean days: 4 in a row. Worker healthy.
- **Mistakes.**
  - The first band simulation ran old code because a commit hook had stopped the commit; it was cancelled and re-run.
  - One guard suite was run instead of all of them, so #5144 failed CI once.
  - A test stub made the sweep tests wait 15 real minutes.
  - "24K (999)" was on the bill checker without a source; the verifier caught it.

## Session 2026-12-26 11:05Z onward: "no live price" (laptop off), share menu, status since 12-20

- **Merged 12-26: #4949, #4950, #5131, #5002, #5136, #5137**, plus this docs PR. Both gates passed on each.
- **P0, no live price: DONE.**
  - Cause (VERIFIED, Windows System log): the laptop was shut down from the Start menu 2026-12-21 11:28:49Z and started 2026-12-26 11:01:18Z. No Tanishq reading between 12-21 11:19:37Z (Rs 11,695) and 12-26 11:13:37Z (Rs 11,715).
  - The page showed its labelled estimate throughout (about Rs 11,729 at 11:06Z, headed Chrome). check-price, the Worker and IBJA were healthy; 12-25 was an IBJA holiday.
  - The alarm paged GG four times (12-22 08:35Z, 12-23 08:36Z, 12-24 11:36Z, 12-25 14:01Z after a failed first try), but never named the laptop.
  - #5136: the banner no longer says "just now" beside "5d ago"; the pages name the laptop when the shop reading is the only stale signal; the daily check no longer says "System working normally" about an old reading.
  - Recovery: ci-health run 51953096609 (13:16Z) green; the 14:20Z visit succeeded (run 51960269497).
- **Share UI: DONE, live (#5131).** One header share icon: the native share sheet where the browser has one, else a menu with WhatsApp and Copy link. Verifier PASS.
- **Status:**
  - ADR 082: bands 8/15, P4 7/20; projected looks 2027-01-05 and 2027-01-13 if every later weekday pairs.
  - Hourly live model: 5 live days in the morning window, 6 in the afternoon window.
  - W2: 35 of 40 forward decision days. Clean days: 4 in a row (12-22 to 12-25).
- **A2: DRAFT #5144**, the live path for P4 and the bands, OFF. Independent review done; four readings for GG are in FOR_GG.
- **Dependabot:** #5002 (soupsieve) merged. #5001 was stuck because its lint dispatch had landed on the commit before the lock push; #5137 makes the sweep confirm a run on the exact commit.
  - Still open: when one floor merges, the others are behind. The sweep comments `@dependabot rebase` (#5001, 14:31:51Z); no answer from Dependabot by 14:41Z.
- **B2, bill checker: DRAFT #5148**, flag `bill_checker` OFF, English only. It waits for #4954, because both change the build tags.
- **B1, B3, B5: not started.** B4 stays design only.
- **Mistakes:** a `sed` on `tests/test_notifications.py` and another on `app.js` flipped CRLF to LF. Both were restored before merge or review. The first version of the A2 "off" test could not fail (its exception was swallowed); the reviewer's planted defect found it.

## Session 2026-12-20 06:25Z onward, GG status and decisions (Worker redeployed; #4923 merged by GG; A2 decided)

- **Merged 12-20 by CC: 9 of 10 before this PR.** Two came earlier (#4914, #4922); the rest are below. Both gates passed on each.
  - #4924 and #4925: docs.
  - #4936: ADR 082 Interpretation 1.
  - #4937: Search Console steps and the search design.
  - #4938: canonical link and sitemap. Verifier PASS; headed check.
  - #4942: visitor totals exclude GoatCounter events.
  - #4944: WhatsApp share. Verifier PASS, two test gaps fixed; headed EN/HI at 360/390/1280.
  - DRAFT for GG: #4940 (ADR 082 band look tool and the effect-guard allow-list).
- **Item 1, A2: DONE (record), tool DRAFT, two more questions.**
  - GG's reading is recorded as Interpretation 1 in ADR 082. It has its own frozen hash, `ffb9bb89...`, while RULE's hash `ebe26ed3` is unchanged.
    - Why a separate hash: the encrypted record stores RULE's hash and `load_record` refuses any other, so changing RULE would stop the shadow.
    - The second commit made two points explicit, both following the frozen pairing and ADR 081: AM-target entries are outside the band test, and widths are in ln-price units.
  - No shadow data was read: there is no plaintext record in either checkout, and the effect guard passes.
  - #4940 adds `scripts/look_adr082.py`. It refuses before 15 paired days, counting before reading any price, and no workflow runs it. 11 tests use synthetic records only.
  - New questions in FOR_GG:
    - (1) ADR 081's DM implementation needs n >= 30, but the band look comes at 15.
    - (2) P4 can't pass rule v7 as written: no coverage history, no p_up, not live-capable.
- **Item 2, Worker check: WAITING ON DATE.** The first weekday slots are Mon 12-21: 05:30Z and 08:30Z.
- **Item 3, discovery: 3a/3b done; 3c designed; 3d live after merge.**
  - Search Console steps are in FOR_GG. They use a URL-prefix property, because `github.io` DNS isn't ours, and the HTML-tag method.
  - Live since `b732c2e5` (VERIFIED with curl 07:15Z): `sitemap.xml` returns 200, the canonical link is served, and the SW is v115.
  - Lighthouse (mobile, snapshot mode, local copy with GPC on): SEO 100, Accessibility 100, Best Practices 100. Performance was not measured.
  - Hindi has no URL of its own, so Google only sees English. The design proposes `/hi/` first, and no city pages until there is true per-city data (doorway-page risk).
  - GoatCounter's API counts events inside `total`, so the visitor reports now subtract `total_events` (#4942). The site sends no events before #4944, so the B0 numbers are unchanged (INFERRED from the code).
- **Item 4, B4: local CPU estimate recorded in `docs/design/PRICE_ALERTS.md`.** About 1.2 ms CPU per encrypted push in Node WebCrypto, roughly 8 per 10 ms. It is not the gate: a real Worker measurement is GG's call.
- **Item 6, weekly backtest: DONE.** Run 50595998307 was 5 h late (scheduled 02:00Z, ran 07:22Z). It was the first naive-only run: 311 folds, naive flat-hold MAE averaged over 5 days ₹242.3 (h1 124, h2 193, h3 249, h4 299, h5 347; VERIFIED from the run log). Bot PR #4943 merged 07:28Z.
- **Mistakes:**
  - A `sed` on the CRLF `lint.yml` rewrote every line ending. I repaired it in place with a script, and the diff was back to one line. The hook forbids `git restore` while the tree is dirty, so I made a WIP commit first, and that commit carried a needless `--no-gpg-sign`. No signing is configured, so the flag had no effect.
  - A stray `python -` in one command was refused by the hook; nothing ran.

## Session 2026-12-20 03:57Z onward, GG status brief (merged #4912/#4913; schedule: Worker, not cron)

- **Merged 12-20: 3 of 10.** #4914 (docs), #4922 (Worker slot windows; verifier PASS on 6 items, all 3 mutations caught; both gates) and #4924 (B4 design, docs). Both gates passed on each.
- **B0, visitors** (VERIFIED, run 50578249405; decrypted locally, aggregates only):
  - Weekly visitors, Monday-start UTC weeks: 10-05 (tracking began Fri 10-09) 18; then 43, 30, 37, 39, 23, 37, 29, 38, 26; week of 12-14 to Sun 03:00Z 27 (partial).
  - Over the 9 full weeks 10-12..12-07: mean 33.6, range 23-43. Linear slope -1.03 visitors a week, p 0.26; Spearman -0.44, p 0.23. That is no measurable trend.
  - No referrer host reached the 3-visit naming floor in any week.
  - The scratch deletion of the one-time key and the decrypted file was denied in auto mode. See FOR_GG.
- **Item 2, Worker windows:** #4922 merged (27530982).
  - `shadow_am_0530` and `shadow_pm_0830`: Mon-Fri, 60 min, opening at ADR 082's 05:30Z and 08:30Z slots, with two ticks each.
  - No frozen rule changed: no file under `ml/` is touched, and the tests read the frozen file.
  - `/status` lists all six windows. Still one Cron Trigger.
  - It takes effect only after GG's redeploy (FOR_GG). The first dispatches come Mon 12-21 at 05:30Z and 08:30Z.
- **Item 3, narrowing card:** DRAFT #4923, the producer (`ml/narrowing_block.py`).
  - It is gated by the flag and by a source file. `forecast.json` is byte-identical today.
  - The real `app.js` validator agrees with it on 7 blocks.
  - The source writer is left to the A2 promotion PR, because of the ADR 082 effect guard.
  - Hindi round 3, blind LLM consensus: 9 of 14 strings pass every kept judge; 5 are contested by one judge each. llama3.1:8b was dropped at calibration (0.844, down from 0.906 on 12-14).
- **A1:** unchanged over the weekend (VERIFIED, run 50568506599): bands 4/15, P4 4/20.
- **A2:** BLOCKED on two interpretation questions for GG; the ADR 082 rule is silent on both (FOR_GG). Nobody has scored any entry.
- **B1, silver:** not built.
  - VERIFIED from ibjarates.com, 2026-12-20: the dated AM/PM history tables carry `Silver 999` in Rs/kg.
  - Several readers loop over every `am_*`/`pm_*` column (`ml/ibja.py`, `ml/ingest_checks.py`, `scripts/ibja_store_counts.py`), so silver needs another prefix.
  - Storing it in `ibja_rates.parquet` (already encrypted and committed) and in `ibja_derived_prices.json` needs no workflow change.
- **Weekly backtest:** not yet run at 04:21Z. It is scheduled for Sunday 02:00Z and GitHub has delivered it 7-13 h late.

## Session 2026-12-19 to 2026-12-20 (UTC), brief "FULL AUTONOMOUS MODE" (GG 2026-12-20: forecast accuracy first)

- **Merged 12-19: 7 of 10.** All passed both merge gates, and a verifier ran before each live-effect merge. Master `lint` was green after each one (VERIFIED, gh run list).
  - #4901: ADR 082 paired-day log line.
  - #4904: ADR 085 registration and writer.
  - #4906: shadow-085 workflow. Run 50544176843 created the orphan `shadow-data` branch, holding ciphertext only.
  - #4905: ADR 086 registration and writer.
  - #4907: ADR 087 registration, P4 against the live hourly model in the morning window.
  - #4908: shadow-data branch new-record fix, plus a per-attempt absence re-check.
  - #4909: shadow-086 workflow. It also wired ADR 062's Kalman shadow, which had never run. Run 50548727046 wrote the first Kalman entry.
- **A1, ADR 082 shadow** (VERIFIED, check-price run 50551046406, 2026-12-19 23:01Z):
  - Paired days: bands 4/15, P4 4/20, band days 12-15..12-18.
  - Entries: 19 (AM 10, PM 9), none unresolved. Skipped: `stale_bars` 2.
  - Projected looks, if every later weekday pairs: bands 2027-01-04, P4 2027-01-11.
  - The two skips (VERIFIED, log scan of every check-price run since 12-14): AM|2026-12-16|3 (run 49729097986) and AM|2026-12-17|1 (run 49956415990).
  - Yahoo's 1 h bars fetched now show no gap over 3 h at either slot, or at either last fix. So the CI copy was behind at fetch time (INFERRED). Known-at discipline means that cannot be repaired after the fact.
  - The structural loss is bigger. A slot is logged only by a run starting within 90 min after it (frozen `slot_lateness_minutes`). Check-price's cron `37 1-22/3` has no run in the window of AM slot 05:30Z (05:30-06:30) or PM slot 08:30Z (08:30-10:00). Those two slots depend on laptop-started runs. The fix is a schedule change, so it is in FOR_GG.
- **A3, narrowing card:** DRAFT #4912.
  - Flag `narrowing_range` is OFF. With the flag off and a valid block served, the DOM equals master's (452 elements, same tag/class hash; VERIFIED in Chrome).
  - Design review: SIGN OFF WITH CONDITIONS, all six conditions PASS. Its copy fixes are done: "official 22K rate ... not the shop price", "Estimate issued", "the latest estimate's range".
  - Verifier: no blocking findings. The six validation tests and the escape test it found missing are added (50/50 pass).
  - CI all green. It is a draft because of size (about 1,530 lines).
  - Before the flip: native Hindi review, and a producer for the `narrowing` block.
- **A6:** the site already shows the P3 live record (live monitor n_live 46, coverage 0.717; VERIFIED, live forecast.json at 23:01Z). The hourly block is absent outside its windows; re-check on a weekday.
- **B0:** DRAFT #4913 (dispatch-only encrypted visitor history). It must be merged before it can run. visitors-weekly.yml and its no-upload guard are unchanged.

## Session 2026-12-16 to 2026-12-17 (UTC), brief of 12-17: ADR 083 live check, clean-day count, small fixes

| Item | Status | Evidence |
|---|---|---|
| 1a hourly model live, afternoon window | DONE (VERIFIED) | #4694 merged 12-16 19:51Z (`7ba3c4ba`); first run 49889535654; `forecast.json` (#4756): `model_version hourly_pass_through_pm_to_am`, `hourly_live.live true`, `demoted false`, leak guard 0 violations; record sealed (only `.enc` + `.sha256.json` on master); both demotion states `demoted false`, `reasons []` |
| 1a after_us_close stays P3, no hourly trace | DONE (VERIFIED) | run 49926845186 (23:00Z, Worker dispatch), publication `5a7e2a02`: `next_fix: mode=after_us_close`, `model_version nextfix_p3_v1`, next_fix key set identical to the last pre-merge after-close publication (`bec76e4c`), no hourly key anywhere, 0 "apply failed"/"prepare failed" lines; `hourly_live._apply` returns `out` itself for this mode (line 137) and three tests on master pin it. `Append IBJA rates` exit 1 ("Rates will be uploaded soon") is the same as on the 12-14 and 12-15 nights (step `continue-on-error`, conclusion success) |
| 1a morning window | WAITING ON DATE | first run after the 12-17 AM fix |
| 1b real-data replay on CI | DONE (VERIFIED); PR #4765 DRAFT for GG | runs 49891508789, 49892034925: code check 28/28 and 32/32 exact, max diff 0.0; fresh-bars check 12 differences, all from bar values the feed revised after logging (max relative change 0.0007); no revert |
| 1c live page EN/HI, 390 and 1280 px | DONE (VERIFIED) | `reports/screenshots/adr083-live/`; new method label and note present, no test or look figure shown as a live record, 0 console errors or warnings |
| 1d digest line, demotion state | DONE (VERIFIED) | digest run 49890536679 carries the one-line announcement; both windows `demoted false` |
| 1e live days | 0 per window at 12-16 | first live-record look at 10 live days per window |
| 2 clean-day count | MERGED #4763 (`963c74ca`, verifier PASS); first real run with the 12-17 digest | skipping `[skip ci]` commits DISPROVED: 44 required check runs on 537 such commits (all 703 since 11-22); instead: a 14-day window, a cache between runs, retries and a 170 s budget, and a "not measured today" note line. **True count 0 of 14** (12-05..12-14 clean, 12-15 not clean: C1 forecast 11.0 h old) |
| 3a dispatcher network wait 15 min | MERGED #4759 (`6ff849a9`) | takes effect only after GG pulls the primary checkout and re-registers (FOR_GG.md) |
| 3b ibja-store-counts Monday start | READY #4760 for GG | touches `check-price.yml` |
| 3c pip pins match the lock | MERGED #4764 (`7d4be741`) | fails on the #4689 drift (planted copy) |
| 5 Dependabot | MERGED #4767 (`b08ea4d5`, verifier PASS) | pdfplumber 0.11.11 floor and lock (pypdfium2 5.15.2 with it); replaces #4256, closed. Next: one of #4472-#4476, #4700 on 12-17 |
| 1b note | #4765 DRAFT | CI fails the ADR 076/077 effect guard (the replay imports `ml.hourly_beta05` to reuse the look's selection); the guard was not edited; options (a) classify, (b) close, in the PR body |
| merges 12-16 (UTC) | 5 of 10 | #4759, #4763, #4767, #4764, #4766; master lint green at `757e7a2e` |
| GG status 12-17: Worker 4th window | MERGED #4772 (`cedaeeda`, verifier 6/6 PASS); awaits GG's redeploy | 12-15 verified: GitHub cron delivered none of 13:37/16:37/19:37/22:37, laptop off from 13:00Z (missed 14:20Z and 20:10Z visits), forecast `predicted_at` 12:01Z -> 23:01Z = 11.0 h. New window `us_session` 17:15: largest start gap 11 h 05 -> 7 h 55; worst case with ticks 8 h 15 (< 9 h C1); tests pin both |
| #4765 | CLOSED per GG | one-line comment; replay result stays in this log; ADR 077 guard unchanged |
| pdfplumber real PDF (item 5) | DONE (VERIFIED) | analysis run 49932842339 from branch `investigate/ibja-pdf-parse-check` (no PR: it would add an `analysis.yml` option): pdfplumber 0.11.11 / pypdfium2 5.15.2 parsed the live 30-day PDF, 23 days 11-13..12-16, 230 rate cells compared with the store: 230 equal, 0 mismatch, max diff 0.0 |
| Worker `us_session`, first day 12-17 | VERIFIED | Worker dispatch run 50114540524 at 17:30:27Z, "Check Gold Price [dispatch: worker]", success. Dedup: last dispatch stayed 17:30Z through later ticks while GitHub's cron ran 18:36Z and 22:59Z |
| Morning hourly window 12-17 | VERIFIED | run 49996788961, publication `c8417b9a`: `hourly_pass_through_am_to_pm`, live, leak guard 3 inputs / 0 violations, not demoted, live record written (1343 -> 1694 bytes) |
| Clean-day count | 2 of 14 (VERIFIED) | 12-16 and 12-17 clean, 12-15 not clean (C1 11.0 h). Digest 12-17 run 50082733966 measured 1/14 in 75 s cold and saved its cache; 12-17 measured locally 12-18 with master's script |
| Chronos retirement (GG item 1) | STOPPED: user-facing | `app.js:2786` direction-off paragraph and `how-we-know.js:240-305` (Direction section, 5-day AI accuracy paragraphs, from `chronos_companion.status` and `backtest.json` `mae_5d_avg_chronos`/`dir_acc_5d_chronos`) are visible today. #4700 untouched |
| Dependabot lock refresh (GG item 2) | MERGED #4805 (`10937847`), #4826 (`29e66493`) | live on #4474 (run 50240776531): lock refreshed and pushed; found a workflow's inline pin it cannot change (now named, and the run fails loudly). The Dependabot-triggered path (pull_request_target) never started: GitHub blocks it on public repos by default and GG declined to allow it (2026-12-19), so it was replaced by a 2-hourly sweep plus check-price's starter; proof on Monday 12-21's batch |
| Dependabot one/day | 12-17: #4790 soupsieve merged (`77738dd5`, #4473 closed); 12-18: #4474 READY for GG (gates 3b, 4) | verifier: crypto round trip both directions 50.0.2 <-> 51.0.1 |
| 15-min network wait (item 3) | CODE LIVE | primary checkout at `14277b17` has `NetworkWaitMin = 15`; tasks `PT30M`; first dispatch on the new code 07:30 IST (02:00Z) 12-17; the wait itself shows in `dispatch_trace.log` only as `OFFLINE try N` when the network is down at start |
| 4 daily | DONE | ADR 082 shadow 9 entries, 0 unresolved; 2/15 band days, 2/20 P4 days (PM fixes 12-15 and 12-16); after-close delay 14 days: median 45 min, worst 475 min (12-03), 1 day with no run (12-02) |

## Session 2026-12-14 (UTC), brief of 12-14: ADR 082 shadow, R4c, unexplained misses

- Queue vs GitHub at 04:03Z and 04:48Z: matches the resume note (only Dependabot #4254-#4256, #4472-#4476 open; #4663 merged by GG 12-14 04:02Z). The 6-day gap 12-07 to 12-13 (loop died) is already reported.
- Item 1+2 (ADR 082, DRAFT #4674, branch `feat/adr082-registration`): DONE as code, WAITING ON GG to merge (gate 3 fails by size and `check-price.yml`). Rule hash `ebe26ed3...a682`, `registered_from` 2026-12-14T18:00Z. R4c constants per fix kind from CI run 49213971194 (VERIFIED): PM k 0.9359 (CI 0.875-1.019), AM k 1.0983 (CI 1.012-1.205); pooled k 1.0209 (CI 0.943-1.078) contains 1, so the 83.4% over-coverage of ADR 081's gate sample is a PM-subset effect, not a general one. Full local suite 3,891 passed, 1 failed (`test_tanishq_timed_visits` load flake; 38/38 in isolation). Verifier: PASS on workflow, writer, hash; it planted 4 defects and 3 slipped through; fixed in `da5dfa5c` and re-planted (D3, D4 now fail the new test).
- Item 3 DONE, merged #4675 (05:46Z, self-merge 1 of 10): 160 live folds, 37 missed, 14 unexplained; the reaction error U has the sign of the error in 14/14 and alone exceeds the half-width in 9/14 (post hoc, n=14, exploratory); the empty (6,10] h bucket is the issue schedule (only the AM 22:15 slot is in it, and the sample is PM-judged). Brief's P3 slope 1.64 not reproduced (1.213 all folds, 2.168 over the 14). Run 49220336974.
- Item 4: design only, DRAFT #4682 (flag-less; nothing in `app.js`/`i18n.js`/`forecast.json`). Self review at 14:10Z found a row labelled 10:30 that carried the pooled [1,3] h bucket mean, bare UTC times and an unlabelled bar; all fixed (758e0b2d), screenshots regenerated. Hindi checked blind by three models (LLM consensus, not native review); three strings changed.
- Dependabot: #4678 merged 08:11Z (pyyaml 6.0.4 floor and lock, replaces stale #4254; self-merge 2); #4689 merged 14:10Z (the same pin in `bot-pr-sweep.yml`, verifier PASS; self-merge 3). #4255 was already closed 12-07 (superseded by #4475). Stale branch `feat/adr081-p4-r4` deleted after a separate safety check. Remaining Dependabot: #4256, #4472-#4476.
- #4674 had conflicts with master (analysis.yml and the list-shards test, both from #4675) and two red checks, `lint` and `newest-allowed-versions` (ADR 080's inert-module allow-list test matched ADR 082's own import). Fixed (26de89ce, merge d9b23ea9), CI 14/14, merged by GG 13:37:22Z. First post-merge check-price run (49299052469): shadow step ran with 0 entries (before `registered_from` 18:00Z), only `.enc` and `.sha256.json` committed, 0 artifacts; record in `docs/analysis/ADR082_REGISTRATION_2026-12.md`. Paired days 0/15 bands, 0/20 P4.
- ADR 077 look (via the starter, run 49263228741, 10:16:49Z, workflow_dispatch): rule hash matches; PASS on beta 0.5 on both windows (morning change -40.9% CI95 [-51.0, -26.9] n=28, afternoon -29.2% CI95 [-40.7, -19.1] n=32, DM one-sided p=0.0 at alpha 0.025); ONE ops-log line per window at 10:17Z. Promotion is GG's decision (ADR 066, separate PR); nothing live changed. Check that tonight's scheduled run skips.
- Weekly routine, run 12-14 14:13Z: clean except (1) no dispatch for the 12-13 05:40Z timed-visit slot (cause not investigated), (2) the Monday ibja-store-counts run not yet seen at 14:13Z (last 12-07, success), (3) the primary checkout is 237 commits behind origin (GG's uncommitted settings file there; untouched). After-close delay 12-07 to 12-13: 45 min each; 14-day median 45.45 min, worst 475 min, one day with no run (12-02). Clean days 9 of 14 (12-05 to 12-13); 12-14 judged after the day ends.
- Still to do: the 12-14 after-close delay and clean-day verdict, the first real shadow entries after 22:15Z, confirm tonight's scheduled ADR 077 run skips.

## Session 2026-12-13 (UTC), brief of 12-13: status since 12-07, ADR 081 runs

Premise corrected: the 12-07 follow-through had NOT merged (#4449, #4450, #4452, #4453 were all open; the 12-07 loop stopped at a no-op wakeup at 11:12Z, a 6-day gap).

| Item | Status | Evidence |
|---|---|---|
| #4450 (ADR 081 frozen, hash `6222db29...`) | MERGED 12-13 | It had failed lint and newest-allowed-versions since 12-07 (run 47773542488): `tests/test_adr076_effect_guard.py` BETA05_REGISTRY had no entry for `ml/experiment_family_081.py::<module>` (its text names "P4_beta_0.5"). My mistake: I ran only the new tests, not the guard suites. Fixed in `ecb497cb`; all required checks green; merge gate eligible. |
| #4452, #4449, #4453 | MERGED 12-13 | #4453 needed a merge of master (only the generated `Updated` line of MODEL_STATUS.md conflicted; regenerated with `--render-only`, no diff). |
| Premium decomposition run | DONE | run 49161541870 on `ebd23493`. 37 of 160 live folds missed: 21 world move after the forecast, 1 premium alone, 1 both, 14 neither. |
| Q1-Q4 run | DONE | run 49162493861 on `467791cb` (dispatched from the branch: PR #4663 fails gate 3 because `analysis.yml` is not an analysis-only path and 503 lines exceed 400, so it is DRAFT for GG). All 4 rejected by BH q=0.05: P4 beats P3 (p 0.016, n 110) and hold (p 7e-12); R4 beats the current range (p 5e-10) and E3 centred on P4 (p 0.0084). R4 fails the frozen Wilson gate (lower bound 0.802, needs to contain 0.80), so it does NOT enter the shadow; P4 does. |
| Results report | MERGED #4664 | `docs/analysis/ADR081_RESULTS_2026-12.md`, run reports under `reports/adr081/`. |
| Worker | HEALTHY | after-close delay 45 min on each of 12-07..12-12 (target 90), `scripts/after_close_delay.py`; 18 worker-titled runs since 12-07, none failed. 12-13 value pending the 22:15Z close. |
| ADR 076 / ADR 077 looks | 076 taken 12-07 (ops log: pass on beta 1.0, change -50.3%, n 23); 077 automatic daily, first eligible Monday 12-14 | not re-run by hand |
| Clean-day count | 8 of 14 (12-05..12-12) | `scripts/clean_day.py --start 2026-12-01` (takes minutes; runs that time out show "unknown"). Not clean: 12-03 (forecast 14.9 h old), 12-04 (11.7 h old): the late after-close forecast the Worker was built to fix. Earliest 14 clean: day 12-18, judged 12-19. |
| Fraunces headings | LIVE | SW v111; real installed Edge headless screenshots at scale 1, 1.25, 1.5 of the live page: heading "g" whole in "How much would you pay?" and "What's moving the price?" (viewed 1.25 and 1.5; 1.0 taken, not viewed). |
| E3 and P4 forward shadow | NOT BUILT | needs its own registration instant and at least 15 paired forward days (ADR 079 as amended); next. |

Self-merges 12-13 UTC: 5 of 10 (#4450, #4452, #4449, #4453, #4664).

## Session 2026-12-07 (UTC), briefs of 12-07: Worker proof, ADR 080 results, ADR 081

### Worker dispatch proof (item 1), IN PROGRESS (2 of 3 checks done)

- 12-06 22:45Z window FAILED. Cause (GG, confirmed by the fix): version `dc02a05d` was deployed from another branch (older Worker code). GG redeployed from master 12-07: version `d31640a4`, build `worker-status-1-20261206`.
- Check 1 VERIFIED: 07:30:25Z tick dispatched window `ibja_am`, HTTP 204; run 47772345281 created 07:30:27Z, event workflow_dispatch, actor `gaurav-gandhi-2411` (token owner), title "Check Gold Price [dispatch: worker]", conclusion success (`gh api .../check-price.yml/runs`, `GET /status`).
- Check 2 VERIFIED: the 08:00:25Z tick wrote `outcome: a run already exists since the window opened`, `lastDispatch` unchanged at 07:30:25Z, and the run list at 08:05Z shows no second worker run (`/status` and `gh api` read 08:05Z).
- Check 3 PENDING: the 22:45Z window tonight must dispatch once; after-close delay (first run minus 22:15Z close) is logged daily for 7 days, target under 90 min. Day 1: pending.

### ADR 080 results and ADR 081 (items 2 and 3)

- ADR 080 report merged (#4433): `docs/analysis/MODEL_EXPERIMENTS_2026-12.md` (runs 47727757388, 47728831436, 47730440355). Only R1 (E3) enters shadow.
- ADR 081 frozen at `6222db2974beb1bc84ae81aa29fae3d81d46d836da5e1a7b85c16f2a873d8d90` in #4450 (open, merges from 12-08 00:00Z; 10 of 10 merges used 12-07). No ADR 081 result is scored before #4450 merges (GG).
- claude-config #88 (DRAFT): PreToolUse guard against branch switches over a dirty tree; selftest 614/614; GG merges and installs by `git pull` in `C:\Users\gaura\.claude`.

## Session 2026-12-05 to 2026-12-06 (UTC), brief of 12-05 plus GG's 12-06 correction

Merges 12-05 UTC: 1 of 10 (#4367). 12-06 UTC: #4387, #4390, #4391, #4393, #4400, #4404, #4405, #4408, #4407, #4409 (10 of 10, cap reached; plus bot PR #4389).

| Item | Status | Evidence |
|---|---|---|
| Phase 0 premise check | DONE | None of the brief's "landed since 11-30" items exist on master; only bot commits and my 11-30 merges (VERIFIED, `git log origin/master`). Full health table still to write. |
| Phase 1 headings, neutral wording, day-move verdict | DONE and live, #4367 (verifier PASS) | Three boxes shorter than their font line box fixed (hero 57.4 vs 77 px, app title 20 vs 25, verdict headline 18 vs 19); heading-room headless test (EN+HI, 390+1280) fails on master, passes on the branch; "How today's price compares"; flat week next to a day move of at least 100 says both. Live check 12-05: SW v106-20261205-heading-room, Hindi and English strings served. NOT reproduced: a clipped "g" on the h2 headings in desktop Chromium. GG uses Edge: reproduction at 100/125/150% scaling is the next item. |
| A1. PM-fix refresh bug | DONE, #4387 (verifier PASS) | Root cause: `append_ibja_today` upserts only today's row; the monthly backfill reads a 30-day PDF and the null-filling logic (#2802) arrived after the May rows left that window. Fix: `ml.ibja.refresh_recent_null_pm` (7-day look-back, null cells only, PDF read only when a row needs it, never fails the append step). Replay test of the May shape. A real null cell filling on a live run is still to be seen (needs a day with a null PM row; none today). |
| A2. Backfill of the 8 May PM cells | DONE | Report run 47616617651, write run 47616704286, bot PR #4389 merged. Source: Wayback capture 20260615044446 (its PDF is the only one still served; the 05-30, 06-10 and 06-23 captures return 404). 8 of 8 dates, 40 PM cells filled; cross-check: the PDF's 40 AM cells for those rows equal the stored AM cells (40 of 40). There is no second PM source. Store counts run 47617078437 (VERIFIED): 314 rows, zero_cells = 0, `pm_999` null cells 1 (2026-11-10, a `-` in IBJA's own PDF). |
| A2. Calibration before and after | MEASURED, run 47616617651 | IBJA to shop-price fit: n_pairs 136 to 144; slope 0.9814 to 1.0179; intercept 450.7 to 4.8; 80% band half-width 43.7 to 52.6 Rs/g (wider by 20%); out-of-sample residual sd 52.5 to 53.7 (n_oos 106 to 114). The refit itself happens when ten new pairs accrue. |
| FOR_GG items 3 and 4 | REMOVED | GG decided both on 2026-11-30. |
| B1. Honest range wording | DONE and live, #4391 (verifier PASS) | Main card and how-we-know now say "shown live on N days; the real price stayed inside it on K"; below 10 live days or without a checked monitor: "Still building a track record". Verifier gap (no test for `checked:false` on how-we-know) closed in the same PR. Verifier-listed leftovers `methBandAccuracyText` and `methCoversMoves` are scheduled (GG 12-06). Live headed-browser check still to do. |
| B2. Did the coverage alert fire? | NO, by design | e-value 3.534 against the pre-registered threshold 150 (ADR 075; first look at 10 live days, alert only). Not clearly below 80% on that evidence, so nothing was wrong; threshold unchanged on GG's instruction. Source: `data/forecast.json` `next_fix.demotion.live_monitor` of 2026-12-06. |
| 1. Edge cropping, 100/125/150% | DONE, #4393 (verifier PASS) | Edge 158, 12 configs (scale 1/1.25/1.5 x 390/1280 x EN/HI), pixel check that opens every clip: pre-#4367 the verdict headline was cut at 1.25 (1280 EN) and 1.5 (1280 HI); post-#4367 nothing is cut. The h2 headings ("good", "moving") were not cut in any config before or after: NOT reproduced. Headless test now runs all three scales; EN day-move headline "Flat week, big move today" (1 line at 390 px; was 2). |
| 2a. After-close measurement | MEASURED | 400 `check-price` runs, 2026-11-22..12-05: first run after 22:15 UTC came median 168 min late, worst 475 (12-03), no run within 8 h on 2 of 14 days; only 2 of 14 days had a run inside the first 105 min. Hourly crons do not help: scheduled runs starting 22:45-00:15 UTC on 0 of 14 days (ci-health), 0 (docs-refresh), 2 (bot-pr-sweep), 3 (check-price). `scripts/after_close_delay.py` reports it weekly. |
| 2b. Worker trigger | MERGED #4400, INERT | `worker-deadman/src/dispatch_check_price.mjs`: dispatches check-price in three windows (22:45, 06:40, 11:40 UTC, 90 min each) when no run is in flight or started since the window opened; fails quiet. Needs GG's token and deploy (`docs/FOR_GG.md`). Gap stays open until then. Not proven against real GitHub: no token held by CC. |
| 2c. Token-free trigger | NONE RELIABLE | Every GitHub-hosted starter shares GitHub's cron (numbers in 2a). `GITHUB_TOKEN` could dispatch from another workflow, but nothing reliable starts one. The laptop dispatcher is the only other backup. |
| B-leftovers. Range claims, daily line | DONE and live, #4405 (verifier PASS) | How-we-know hides the band-accuracy section while the model is active; `methCoversMoves` removed (EN, HI); `gg_digest` says "the real rate stayed inside it on K of N live days" (floor 10 live days). Live check 12-06 about 11:35Z (headed Chrome, window 501 px not 390): SW v109, EN "24 of 36", HI line present. Not yet checked: 1280 px; `setLang` in place does not refresh the live-record line (follow-up). |
| Phase 2. Range diagnosis | DONE, #4407 + #4408 | CI run 47640795641 (analysis-only, aggregates): held 25 of 37 = 67.6%, Wilson [51.5, 80.4]; late p = 0.292, bias p = 0.388, weekend p = 1.000; width lag best supported (5 of 7 folds 11-17..11-26 missed). `docs/analysis/RANGE_DIAGNOSIS_2026-12.md`. Not reconciled with the monitor's 19 of 31. |
| Phase 3 stage 1. ADR 079 | MERGED #4409, INERT | B1 frozen, sha256 42c1a517...d122; P4 numbers not frozen. Registration instant 2026-12-07T00:00Z. |
| Tokens (GG, 12-06) | VERIFIED | token-expiry run 47679119632 (17:26Z): CI_HEALTH_PAT expires 2027-12-05, CI_MERGE_PAT 2027-10-14. GG set GITHUB_DISPATCH_TOKEN and GITHUB_PR_HEALTH_PAT and ran `wrangler deploy`. |
| Trigger proof, 12-06 22:45Z window | FAILED (VERIFIED 23:51Z, `gh api .../check-price.yml/runs`) | No check-price run after the 20:16Z github-actions[bot] dispatch by 23:51Z, i.e. no run within 90 min of the 22:15Z close. Cause unknown (old code, missing secret, or no cron fire; not distinguishable without /status). #4417 merged 12-07; redeploy command is in docs/FOR_GG.md. Earlier note: At 17:30Z no check-price run on file was started by the Worker (every `workflow_dispatch` run today has triggering actor github-actions[bot], the existing dispatcher). The deploy time is not known to CC; first window to observe is 22:45Z. No version endpoint exists on the Worker and CC holds no Cloudflare credential, so "deployed version" can only be shown by its effects. #4417 (open) adds `GET /status` and the `source=worker` input; it must merge before the Worker is redeployed (an undeclared input is HTTP 422). The Worker's PR-health check has not called GitHub since 2026-11-06 (owner decision in `runCheck`), so there is no PR-health HTTP code to report; `/status` says "retired". |
| 12-07 merges so far | #4416, #4415, #4419 (ADR 080 frozen, hash 6c0f70fa...ed0), #4417 (Worker /status), #4418 (Fraunces headings, SW v111), #4421 (analysis options): 6 of 10 | Verifiers PASS for #4417 and #4418; #4418 verifier D1 (two leftover "this month" driver strings) fixed before merge, D2 (`.signal-label`, `.hdate-divider` unused classes) no render change. #4420 closed, replaced by #4429 (branch prefix). |
| ADR 079 amendment 1 | MERGED #4416 | Width rule "at most 1.10x"; new hash 0ac51a2d...4251 (old 42c1a517...d122 kept). No B1 fold scored: `git grep` of b1_fast_vol / range_challengers = ADR, module, test only (2026-12-06 17:35Z). |
| Cropped "g" (GG priority 1) | MERGED #4418 (Fraunces, not DM Sans, per GG; the sentence "switched to DM Sans" below is superseded) | Metrics hypothesis REFUTED (Syne usWinDescent 495 vs deepest glyph 270; every font passes). Real installed Edge 158, headed, real DPR 1.5 (also 1 and 1.25): glyph whole, not clipped; it is Syne's own flat-footed bold "g" (no alternate in GSUB). Headings switched to DM Sans. GG's screenshot not seen; if still cut after #4418, need its zoom and width. 1f: "9.6% this month" was a rolling 30-day dollar change (`gold_usd_30d_pct_change -9.56`); wording now says last 30 days (EN, HI). |
| Priority 2 experiments | NOT STARTED beyond 2.1 | 2.1 is #4416. 2.2 (one ADR for E1-E6, BH control, hashes), 2.3 (CI backtests), 2.4, 2.5 remain. |

## Addendum 2026-11-29 evening to 2026-11-30 (UTC): C5, ci-health green on recovery, look outcome line, soupsieve

Merges 11-29 UTC: 10 of 10 (#4185, #4189, #4194, #4195, #4197, #4198, #4199, #4200, #4206, #4207). 11-30 UTC: #4214 (soupsieve floor 4.1.3, merge 513ee479, 00:40Z; Dependabot #4062 closed; verifier PASS, lock changed one line).

| Item | Status | Evidence |
|---|---|---|
| C5 in the clean-day definition (GG 1c) | DONE, #4206 | "No required check red on master for more than 1 h" in `scripts/clean_day.py` and CLOSEOUT_PLAN 1b. Replayed on 11-20..28: no verdict changes (VERIFIED: master's lint and pwa-js had 149 successes each 11-10..11-29 and no failures; scraper-dependency-guard has no master-push runs) |
| ci-health green on recovery (GG 3c) | DONE, #4207 (verifier PASS) | A recovering incident (all signals fresh, at least one fresh check) is exit 0 with the state in the job summary; a bad signal, unreadable site or lost page stays red; one page per incident unchanged |
| Readers of ci-health's conclusion (GG queue add) | DONE, read-only, re-run on master 513ee479 | Greps: `grep -rn "ci-health\|ci_health" .github scripts`; `grep -rn "CI Health Check" .github scripts tests docs ml` (only the name line, ci-health.yml:1); `grep -rn workflow_run .github/workflows` (no trigger on CI Health Check); `grep -rnE "steps\.live_freshness\|ci-health.yml.*(conclusion\|status\|success\|failure)" .github scripts` (no match). Readers found, all use `created_at` only: check-price.yml:493 (starts ci-health if the last run is old), scripts/win/tanishq_dispatch.ps1 (`createdAt`), docs/WEEKLY_ROUTINE.md (a human reads the last success; green during recovery is the intended change). The other hits are comments, wiring tests, the ops-log source label, and `ci_health_token_rejected.py`, which runs inside ci-health. Nothing reads its conclusion or the step outcome, so #4207 changes no behaviour except green-on-recovery. Scope: `.github`, `scripts`, `tests`, `docs`, `ml`; the `ci-health.yml:314/340` run lists are check-price runs |
| Look outcomes in the daily summary (GG 3b) | DONE in this PR | `scripts/look_outcomes.py` plus a continue-on-error step in `daily-digest.yml`; one plain line per taken look, verdict only. Proof: a simulated completed look through the real `dated_look_record.process`, then through the note (5 gold lines + 1 look line), 9 tests. Known gap: the previous-digest time can come from a guard-skipped successful run, so a look landing between a real send and a later skipped run could be missed (looks land 07:20Z/07:50Z, the digest around 14:30Z) |
| Soupsieve floor (GG 1a) | DONE | #4214. Proof (VERIFIED): dispatched check-price 46334126283 at 01:18Z on cc6c2577 (contains 513ee479): log shows `soupsieve==4.1.3` installed and the parquet round trip step ran; conclusion success |
| Look outcomes line (GG 3b) | MERGED | #4215 at 01:18Z (verifier PASS; gate and positive check passed). Merges 11-30 so far: 2 of 10 (#4214, #4215). The first digest after it is the first live proof of the line: it appears only after a look is taken (earliest 12-07) |
| ADR 078 stage 1 (GG 2) | DONE, #4220 (verifier PASS) | `ml/afternoon_slot.py`: frozen `RULE` sha256 `ed4ff33d2862f4c3949d611a00da6bc4533dddc5e66ac5f763d5a612dfff0612` (also in ADR 078), afternoon champion loader (missing = hold), record builder (one fold per base fix; base fix and decision both strictly after `REGISTERED_FROM` 2026-12-01T00:00Z; merged 11-30 01:58Z, before it). Inert: nothing imports it, no data file or live module in the diff (tests pin both), the ADR 076 effect guard lists it. DEVIATION to tell GG: alpha for this challenger is 0.0125, not the design's 0.025, because his condition "no looser than v7" and v7's 0.05/3 = 0.0167 per challenger made 0.025 looser; a test pins every number against `ml.promotion.RULE`. Still to do, each its own PR: persist the folds encrypted before about 2027-03-30 (the shadow log keeps 120 days, the horizon is 180 decision days); the calibration run on the ADR 066 backtest afternoon decisions up to the ADR 076 cut-off (allowance 0.0125; if the sample is too small the candidate stays blocked, the rule is never loosened); the live path (own PR, own verifier, only through rule v7) |
| W2 read automation (GG 3a) | DONE, #4222 (verifier PASS) | `scripts/w2_read.py` + `w2-read.yml` (daily 08:20Z plus dispatch): counts only before the frozen 40 forward days, then the ADR 074 read once (coverage with a Wilson interval, width at most 10% over P3's), one ops-log line `look taken: adr074:w2_range`, refuses if the spec no longer hashes to ADR 074's `f6a3fe6c...`. Dry-run proof (VERIFIED): dispatched run 46339314232 on master at 02:11Z printed "counts only: 16 of 40 forward decision days" and wrote nothing. The read reaches the daily note through `look_outcomes.py` |
| Reliable second trigger for the dated reads (GG 3a) | DONE, #4226; live proof 11-30 | a continue-on-error check-price step starts adr076-look (after 07:50Z), adr077-look (after 08:20Z) and w2-read (after 08:50Z) when they have no succeeded or running run today. VERIFIED 11-30: GitHub skipped every scheduled run that morning (06:40Z ibja-store-counts, 07:20Z, 07:50Z and 08:20Z reads; the only scheduled check-price between 05:46Z and 10:32Z was 10:32Z). The 10:32Z check-price run (46400949380) logged "adr076-look.yml: due and not run today; started it", the same for adr077-look, and "w2-read.yml: already ran or running today (1)" (the 02:11Z dispatch). The two looks (runs 46401794935, 46401800292) printed counts only (morning window 18 of 20 fixes, no look day; afternoon look of 11-23 re-read, not retaken) and wrote nothing to the ops log. Finding: GitHub's cron skips whole mornings; the scheduled-only runs cannot be the sole trigger, which is why the starter exists. The first *scheduled* (cron-started) look runs did not happen, so that item is proved through the starter, not the cron |
| ibja-store-counts, Monday 11-30 | DONE (manual dispatch) | The 06:40Z cron was skipped, so run 46371423014 was dispatched at 07:08Z: 309 rows 2022-01-19..2026-11-27, zero_cells = 0 (VERIFIED), pm null cells 9 per column and am 0 at that time |
| Integrity finding on 2026-11-27 (GG 11-30 add 1) | DONE, #4239 | Cause (VERIFIED, yfinance read 11-30): COMEX GC=F has no close on 2026-11-26 (Thanksgiving), so the 11-27 IBJA rate was compared with the 11-25 close 3535.8; the 11-27 close was 3639.6 (+2.9%). Ratio 1.0622 against a 6% tolerance. The published price was right (re-priced on the 11-27 close it is about 3% off, inside tolerance); no price was changed. Fix: `reference_flags` skips a row whose last COMEX close is not the previous weekday, with a test replaying 11-27 and two controls (a wrong price on an ordinary day is still flagged; a Monday uses Friday). Live run on the published file after the fix: reference OK (before: 1 OUTSIDE). The finding had been logged on every check-price run since 11-29 11:39Z |
| Null pm cells by date (GG 11-30 add 2) | LISTED; backfill is GG's call | `ibja_store_counts.py --null-pm-dates` (#4240), run 46436297487 (VERIFIED): `pm_916` null on 10 dates, all five pm cells each: 2026-05-19, 05-20, 05-21, 05-22, 05-25, 05-26, 05-27, 05-29 (8 weekdays), 2026-11-10, and 2026-11-30 (today; its PM fix is not stored yet, expected). 11-10: the row is `-` in IBJA's own PDF (CLOSEOUT_PLAN row 18), so IBJA did not publish it. The 8 May dates were NOT non-publication days: IBJA's archived 30-day PDF (Wayback capture 2026-06-15 04:44Z of ibjarates.com, parsed with the repo's `process_capture`, read-only) carries a PM 916 rate for 05-19, 05-20, 05-21, 05-22, 05-25, 05-26, 05-27 and 05-29 (and no row for 05-28, a market holiday). They were written by CI before the 17:00 IST fix and never refreshed (docs/PROGRESS.md: write-once until the upsert fix on 06-01). Not backfilled: filling them adds eight AM/PM calibration pairs and shifts the live IBJA band's fit, a live-effect change on stored data that the monthly backfill (new dates only) does not do. Decision recorded in `docs/FOR_GG.md` |
| P3 coverage recomputed (GG 11-30 add 3) | DONE, #4240 and #4241 | `scripts/p3_coverage_recount.py` on the decrypted fold records, run 46438200716 (VERIFIED): since 2026-10-07, 31 live days, range held 19 of 31 = 0.6129, Wilson 95% [0.4382, 0.7627]; the `ml.metrics` cross-check gives the same interval. This is a change from the logged 28 days (19 of 28 = 0.679, [0.493, 0.821]): the three newest days all missed. The interval no longer contains the 0.80 target (upper bound 0.763). `model_demotion_state.json` says demoted = false at 10:32Z (its own rule uses a recent-fold window and a slack, not this interval); nothing was changed. Surfaced to GG as a fact, not an action |
| Engineering declared closed (GG 1b) | DONE, #4218 | `CLEAN_COUNT_START` = 2026-12-01 in `daily-digest.yml` (first full UTC day after closure, never backdated); CLOSEOUT_PLAN section 3 now says closed 2026-11-30, 14th clean day 2026-12-14, declared done 2026-12-15 at the earliest (INFERRED) |

## Session 2026-11-29 (UTC), first session after a 3-day gap (11-26 00:11Z to 11-29 11:17Z)

No session ran 11-26..11-28 (VERIFIED: every PR merged on master since 11-26 00:11Z is a `bot/*` PR; no branch or PR of mine was opened). None of the 11-26 brief's items a-g had started. Merges today (UTC 11-29), in order: #4185, #4189, #4194, #4195, #4197, #4198 (6 self-merges of 10), plus bot PR #4191 (the IBJA backfill I dispatched). A verifier agent passed #4185, #4189, #4195 and #4197 before merge; #4194 (data and docs) and #4198 (CI check hardening, tests only) had CI and the gate.

| Item (11-26 brief) | Status | Evidence |
|---|---|---|
| a. ADR 072 amendment for the hourly model | NOT STARTED, design finding | The ADR 076 pass (run 45653839030) is for the `after_afternoon_rate` window scored against HOLDING the fix. The hourly record that exists (`hourly_shadow`, `predict_hourly`, `CHAMPION_REGISTRY["hourly"]`) is the `after_us_close` window compared with P3 (ADR 066 says this mismatch must be settled by the amendment). Adding it as written would register a record that is not the one that passed. A faithful amendment needs a window-champion (hold vs hourly pass-through, same confidence-sequence machinery, `ret` = 0 for hold) and a live path in the afternoon window; nothing live can change before 20 new forward days after registration. The design is written as `docs/adr/078-afternoon-window-hourly-challenger-design.md` (Proposed; nothing frozen, nothing live; the live comparator in that window is `hold_latest_fix_pm_to_am`, `ml/nextfix.py` lines 1136-1164). Code (record builder, rule slot, calibration, live path) not started |
| b. Dated looks automated | DONE for ADR 076 and 077; W2 not included | #4197 merged 13:26Z (verifier PASS): `adr076-look.yml` (07:20Z) and `adr077-look.yml` (07:50Z) run daily, counts only until a window's look day, one ops-log line `look taken: adr<NNN>:<window>` per taken look (`scripts/dated_look_record.py`), a scheduled run stops before decrypting once everything is announced; the afternoon look is pre-announced. Dry-run proof, dispatched run 46267496246 (success): `after_morning_rate: counts only (18/20 resolved base fixes, 39/28 calendar days)`, `after_afternoon_rate: look already announced`, nothing written. W2 has no read script yet and its earliest read is 2027-01-03 (`docs/MODEL_STATUS.md`): to build before then. The digest line for a look outcome is not built (the ops log and job summary carry it) |
| c. Stale-site alerting | PARTLY DONE EARLIER | The live-freshness alarm (#3359, #3831) already pages once per incident with a 24 h re-page, Tanishq limit 20 h. Read from the ci-health logs: 11-20 19:17Z page "forecast is 13.5 h old"; 11-22 15:24Z "tanishq is 25.1 h old" opened an incident that also held the 11-23 forecast outage (a signal that goes bad inside an open incident joins it without a new page, by design), re-paged 11-23 22:42Z (31 h) and 11-25 03:12Z (60 h). Today 10:31Z it paged again (tanishq 20.2 h). Daily-summary duplicate (11-23 22:42Z dispatch and 11-24 01:48Z late cron, after which the 11-24 evening digest was skipped as "already ran today" and the next one went out 11-25 14:58Z): FIXED by #4195 (verifier PASS), a rolling 12 h window in both the digest guard and the check-price starter; `tests/test_digest_window.py` replays the real timeline. First natural proof: the next digest after 14:30Z today. A flaky non-required check (boundary-leak-check, GraphQL 504 on three of five PR runs) was hardened in #4198. Digest text built from current data today contains gold rates, change, next range and model accuracy only (VERIFIED by running `scripts/gg_digest.py daily`) |
| d. Chart gap and the two moves | DONE | Store rows for 11-20/23 were absent (counts run 46261041177: "2026-11-20 pm cells: row absent", 307 rows). `monthly-ibja-backfill.yml` (run 46261249192) appended 2 rows (309 total); its log shows "Market 24-Nov-26 Holiday" so 11-24 is a genuine IBJA holiday. Counts 46261688411: 309 rows, zero cells 0, 11-23 pm cells present. check-price 46261741762 published 123 rows (was 121). Live page in a headed browser now lists 20 Nov Rs.11,535 and 23 Nov Rs.11,633, console empty. Moves explained from world gold in rupees (-4.79% on 11-20, -3.03% over 11-23..25) in `data/price_move_explanations.json` |
| e. Closeout | IN PROGRESS | pyarrow #4185 merged 11:36Z (verifier PASS; real check-price 46258297170 round-tripped all 5 parquet files). Clean day written: `scripts/clean_day.py` + CLOSEOUT_PLAN section 1b, #4189 merged 12:14Z (verifier PASS; real replay: 11-19 clean, 11-20..25 not clean, 11-26..28 clean). Left: soupsieve #4062 (11-30), then declare engineering closed and set `CLEAN_COUNT_START` |
| f. Small items | PARTLY | `CI_MERGE_PAT` expires 2027-10-14 (319 days, run 46247406280, VERIFIED). Scratch venvs: not deleted yet. Disk: C: free 231.70 GB at session start vs 241.64 GB on 11-25 (the 10 GB drop is not attributed; Docker's `docker_data.vhdx` was the earlier cause, not re-measured) |
| g. CI_HEALTH_PAT | NOT RENEWED | token-expiry run 46247406280: expires 2026-12-10, 11 days left; stays at the top of `docs/FOR_GG.md` |

Health since 11-26 (VERIFIED from runs): check-price 27 of 27 success; ci-health 22 success, 1 failure (the 10:31Z freshness page above); lint 121 of 121; daily digest 6 of 6; token expiry 7 of 7; bot-pr-sweep 10 of 10; Tanishq slots: dispatched runs 11-26: 6, 11-27: 6, 11-28: 5, 11-29: 0 before the laptop booted at 11:13Z (every slot since 11-28 19:51 IST missed: laptop off overnight). P3 (docs/MODEL_STATUS.md, 28 days to 11-26): miss Rs.121.7 vs Rs.140.5 for holding (-13.3%), direction 71.4% (20 of 28), range held 19 of 28 = 67.9%, Wilson 95% [49.3%, 82.1%] (target 80% inside). Demotion false, champion p3, no fallback.

## Session 2026-11-25 (UTC), first session after a 9-day gap

The previous session ended 2026-11-16 17:00Z. Nothing but bot data syncs merged on master between then and
2026-11-25 (VERIFIED: every PR created since 2026-11-16T17Z whose branch is not `bot/*` is a Dependabot PR
(#3924, #3925, #4062); `git log` since then holds only bot data commits).

### 1. Reconstruction 2026-11-16 -> 2026-11-25

| Item | Status | Evidence |
|---|---|---|
| a. yfinance floor | DONE 2026-11-25: #4083 merged 17:01Z (verifier PASS: lint installed yfinance==1.8.0, 3606 passed, 0 failures). First real check-price run on it, 45662171945 (dispatched 17:11Z): success; its macro table matches the standalone fetch (gold_usd 3685.5, 3515.4, 3651.4, 3561.9; usd_inr 93.4653, 93.295, 92.673, 92.9152), "(ii) reference: 42 sampled rows ... OK", `next_fix: mode=after_afternoon_rate Rs.11350 [11162-11538]` (VERIFIED) | Dependabot #3690 closed and replaced. Before opening: yfinance 1.8.0 and 1.7.0, each in its own throwaway venv, fetched identical GC=F and INR=X closes for 10 sessions (GC=F last five 3685.5, 3515.4, 3651.4, 3561.9, 3478.7 vs 3481.2 on the live tick; INR=X 93.47, 93.29, 92.67, 92.92, 92.22), inside 1500-6000 and 60-120. check-price on 1.7.0 (run 45638675340): "(ii) reference: 42 sampled rows ... OK" (VERIFIED) |
| b. Engineering-closed declaration | NOT MADE | No PR merged by the session; 3 Dependabot floors still open (yfinance #4083, pyarrow #3924, soupsieve #4062). No count started |
| c. ADR 076 look | DONE 2026-11-25, late | Gates held on Monday 2026-11-23 for after_afternoon_rate; nobody dispatched `adr076-look.yml` that day (it is manual only). Deviation recorded. Run 45653839030 on 2026-11-25 16:26Z, unmodified: look day 2026-11-23 (the script counts only entries logged before 00:00Z of that Monday and returns the same answer on a re-run). after_afternoon_rate: pass on beta 1.0 (a, b, c all hold): change -22.6%, bootstrap 95% CI [-35.7, -6.3], n = 21; DM one-sided p = 0.0045 (alpha 0.025); coverage 0.857 on n = 21, Wilson 95% [0.654, 0.95], calibration on 46 earlier fixes. after_morning_rate: counts only, 17/20 fixes, 31/28 days: no look yet. Consequence per ADR 076 point 4: the window is eligible for an ADR 072 amendment, which is GG's decision. NOT promoted. The look is spent (final) |
| d. ADR 077 look code | DONE earlier | merged 2026-10-23 as #3068; `.github/workflows/adr077-look.yml`, `tests/test_adr077_look.py`, `tests/test_adr076_effect_guard.py`. The look needs ADR 076's successful run on or after its look day: run 45653839030 qualifies. First possible look Monday 2026-12-14 |
| e1. #3913 lighthouse bot PR | DONE | merged by the sweep 2026-11-16 20:40Z: ops-log "stranded bot PR merged ... stranded 400 min" (first natural stranded-PR merge) |
| e2. Unproven ops-log writers | STILL UNPROVEN | ops-log sources since 11-16: bot-pr-sweep, ci-health, heartbeat, notifications, check-price, price-history-integrity. None from scraper-canary, visitors-weekly or the Windows twin: each writes only on a condition that did not occur |
| e3. Branches | LOGGED | `fix/alerts-one-page-per-incident` (3 commits) and `fix/forecast-down-page-and-dedupe` (PR #3819 closed): content is on master by other commits (`REPAGE_H`, `_valid_incident` in `scripts/live_freshness.py`, `model_pause_lines` in `scripts/gg_digest.py`); `git cherry` shows them as unique because the PRs were squashed. Kept until a separate safety check |
| e4. Primary tree | LEFT ALONE | `docs/closeout-update` checked out with GG's uncommitted `.claude/settings.local.json` and untracked `.wrangler/`; not touched |
| f. Failures since 11-16 | P0 FOUND, FIXED #4082 | see section 2 |
| g. Laptop | Tanishq scrape successes per day (VERIFIED, `scrape-tanishq-selfhosted.yml`): 11-16: 6, 11-17: 5, 11-18: 4, 11-19: 5, 11-20: 6, 11-21: 5, 11-22: 0, 11-23: 0, 11-24: 0, 11-25: 2 (so far). Gap: newest reading Sat 21 Nov 19:51 IST until 11-25 13:50Z (T14 pages at 56 h and 77 h went to the ops log) |
| h. Model | P3 live (docs/MODEL_STATUS.md of 11-22, 26 real days to 11-18): miss Rs.111 vs Rs.133 holding the last rate (-16.5%); direction 77%; range coverage 69% = 18 of 26, Wilson 95% [50.0%, 83.5%] (target 80% inside); fallback not triggered. Challengers all "not yet". W2: 11 of 40 days (earliest 2026-12-29 per MODEL_STATUS; the plan said about 12-25) |

### 2. P0: data PRs blocked by a real market move (DONE, #4082)

- Verified: PR #4011 stayed open 16 h (2026-11-20 09:06Z to 11-21 01:00Z) and #4058 20.7 h (11-23 09:42Z to 11-24 06:23Z); the live page showed stale data; check-price failed at "Sync data via bot PR" in 7 runs.
- Cause: `tests/test_price_history_integrity.py::test_committed_explanations_cover_every_move_in_the_committed_history` asserted every >3% one-day move has an entry in `data/price_move_explanations.json`; real days -4.59% (11-20) and -3.4% (11-23) failed lint on each data PR (7 failed lint runs on bot/data-sync). The script's own header says an unexplained move must not block.
- Fix #4082: the test warns instead of failing; a replay of the 11-20 case pins it. Published gaps still fail.
- Still open: the two moves need a cause and evidence in `data/price_move_explanations.json` (not invented); the published IBJA chart series has missing days 2026-11-20..24.

### 3. Token expiry (CI_HEALTH_PAT, expires 2026-12-10)

DONE: #4084 merged 2026-11-25 (verifier PASS; CI 3613 passed). An expired token now produces one ops-log entry per 7 days instead of failing every ci-health run; proved by running the workflow step's own shell text against a stub `gh` answering the protection call with a 401 (exit 0, one warning, one ops-log annotation), a 403 and a 500 (both still exit 1). token-expiry.yml still pages the phone at most once a day. A real incident after a simulate run still pages exactly once (#3918's test, 11-16). Only one ci-health step uses the token (the branch-protection read); `token-expiry.yml` also uses it for its own probe. Prices, forecast and bot syncs do not use it (grep of `CI_HEALTH_PAT` in `.github`, `scripts`, `ml`: only those two workflows).

### 4. Closeout / count

Open floors: pyarrow #3924 (2026-11-26) and soupsieve #4062 (2026-11-27), one a day. Still to write: the "clean day" definition and its tracking line in the daily digest job summary. Count not started; engineering closes 2026-11-27 if nothing slips, the count then runs 2026-11-28..12-11, maintenance mode about 2026-12-12 (INFERRED).

### 5. Decisions left for GG (in `docs/FOR_GG.md`)

ADR 072 amendment after the ADR 076 afternoon pass (GG's decision, nothing promoted); optional causes for the -4.59% and -3.4% days; `CI_HEALTH_PAT` renewal by 2026-12-09.

### 6. Merged this session (UTC 2026-11-25)

#4082 (P0 moves test), #4083 (yfinance floor), #4084 (expired-token handling): 3 of 10; a verifier agent passed each before merge.

## Session 2026-12-29/30 (UTC), overnight run: forecast research, section bar, silver parity

GG's brief: ship the silver page checks, look for better ways to forecast, then the silver shop price (S1), a section bar (S2) and silver parity with the gold page (S3). Nothing about the live forecasts, ranges or frozen rules changed.

| Item | Status | Evidence |
|---|---|---|
| Silver page live check | DONE | 152 checks good, 0 bad, headed browser, EN and HI, light and dark |
| Silver count in the daily note | MERGED #5329 | |
| Forecast research (ADR 089) | DONE, **no winner** | #5332. Holdout scored once (run 52572156477, commit fc42c6a4): 791 forecasts of 210 rates, 2026-07-01 to 12-11. No candidate beat P4 after Benjamini-Hochberg. No shadow logger built. `docs/analysis/FORECAST_RESEARCH_2026-12-30.md`. The holdout must not be used again |
| S2 section bar | LIVE | #5335 (gold), #5339 (silver, with the history table). Live check 120 of 120. Split in two for the 400-line limit |
| S3 cards, weekly line, purity, making charge and GST | LIVE | #5343, `docs/SILVER_PARITY.md`, `docs/GST_ON_JEWELLERY.md` |
| S3 "What's moving the price?" for silver | #5372, see the next session | a new published figure and a `check-price.yml` step |
| S1 shop price | MERGED by GG 2026-12-30, flag off | #5344. Malabar; terms in ADR 059's addendum |
| Tamil | PARKED (GG, 2026-12-30). It needs a Tamil speaker's review; the branch is kept | the 86 reworded lines were judged again on GitHub runners (run 52579020833). 34 of 400 lines still have two of three judges against them (`wip/tamil-rework`) |

Mistakes and what caught them:

- The bar's links, tapped before the page's scripts had loaded, left the Hindi and silver pages for the English gold page. A verifier found it; fixed before merge and tested.
- A making charge over the limit was told "0 or more". A verifier found it; the message now names the limit.
- Three planted defects in the shop reader's entry point and one in the movers' takedown were not caught by the first tests. Tests were added for all four.
- `sed` was used on `style.css`, which has Windows line endings, and changed them all. Seen in the diff check and repaired before the commit.
- The session stood still for sixteen hours, 2026-12-29 21:47:42Z to 12-30 13:49:22Z. **Cause, from the session's transcript:** it was waiting at an approval prompt. One command edited a scratch file (`sed -i`) and also ran the merge gate from `~/.claude/scripts`. The config guard (`hook_guard_claude_config.py`) answered "ask", because a write and a `~/.claude` path stood in one command, and nobody was there to answer. The first report blamed the laptop sleeping, which was wrong: the transcript also shows the process alive at 22:04Z. A waiting prompt also blocks wake-ups, so a wake-up cannot end it. **Prevention:** no command that writes may name a `~/.claude` path. **Detection:** one line per wake-up below, so a gap shows when the session stopped.

## Session 2026-12-30 (UTC): shop reader, one futures contract, the last hour before the fix

| Item | Status | Evidence |
|---|---|---|
| Malabar silver reader | RUNNING, flag off | first reading in run 52764456311: encrypted store on master, no public file, no rate in the log |
| Its second run | FAILED at the data merge, after a good read | run 52766624017 waited behind the first, had checked out the older commit, and its data conflicted. `shadow-fusion.yml` now checks out the tip of master, as `check-price.yml` does (#5376; run 52782730442 finished cleanly and made no second request to the shop) |
| Silver movers and the contract change | LIVE, #5372 | Yahoo's `SI=F` stepped about 1.2% on 2026-11-25. Now one dated contract on both dates: over 22 days the average distance to IBJA's own change is 0.96 points instead of 1.48 |
| Test that timed out on a data pull request | FIXED, #5381 | run 52686752879: `test_page_v2_headless.js` waited for outside CDNs. Stalling either CDN reproduces it. A check now covers every browser test |
| Bar highlight after a language switch | FIXED, see the last row | the other language's text has another height, so the page slid under the reader |
| ADR 085 near-fix slots | LOGGING, with a limit | 72 entries over 6 weekdays. The 5-minute version is skipped on 47. Yahoo's 5-minute rupee bars stop before 17:00 IST, so it can never work for the morning rate, whose starting point is the 17:00 IST rate, nor at the 11:00Z slot. The rule is frozen; this goes to its first read |
| The site at each issue slot | ONE GAP | 2026-12-14 to 12-30, 13 weekdays: the page was refreshed between the slot and the rate on 12 of 12 (22:15Z), 13 (06:30Z), 13 (08:30Z) and 1 of 13 (10:30Z). A Worker start at 10:30Z is merged (#5384) and takes effect when GG deploys the Worker |
| "How accurate is it?" per window | PREPARED, flag `accuracy_by_window` off, on a branch | live days, average miss against no change, how often the range held; a window appears from 10 live days. Hindi: 6 of 6 lines pass two model families (run 52779808428), not native review |
| Bar highlight, final | LIVE, #5388 (v139) | the first version also scrolled the page and failed its check; the second only keeps the mark. 264 cases, no wrong mark |

## Autonomous run from 2026-12-30 18:15Z (GG away)

One line per wake-up: time, what GitHub showed, what was done. A gap longer than the planned wake-up means the session stopped.

- 2026-12-30 18:13Z: brief saved. Seven PRs merged by CC today. Accuracy section with its verifier. P4 windows answered in `docs/FOR_GG.md`. Cause of the 12-29 stall found.
- 18:20Z: the accuracy section passed its verifier; #5390 merged (v140, live). #5391 (failures behind a green tick are now named) merged about 18:46Z, #5392 about 19:04Z. That is ten merges, the day's limit.
- 19:03Z: quality pass on the six live pages (360 px, light and dark, keyboard, contrast, offline). Lighthouse accessibility, best practices and search 100 except the two tools pages (accessibility 96). Fixes in #5396. Malabar's terms could not be read: its site answered "Maintenance page".
- 19:16Z: #5395 opened: browser tests use their own data, and a recorder names one that does not. 19:19Z: the laptop proof run for the package fixes passed (52821976271).
- 19:30Z to 20:10Z: the shop-price comparison measured on stored history (run 52827361032). The shop fallback built, switched off; its verifier found that an open page kept a removed rate, fixed.
- 20:06Z: twelve more workflows say which of their non-blocking steps failed (branch, with a verifier).
- 20:18Z: Worker `/status`: `worker-status-4-20261230`, seven windows.
- 20:26Z: #5399 opened (both package audits had been failing unseen). The Python half of the live-data guard is written. Lighthouse speed for each page is running on GitHub.
- 20:31Z: first run of the silver forecast shadow (52833328158): stored its empty record; days count from 2026-12-31. `ci-health` copied hidden failures to the ops log for the first time, 20 lines for two causes; now one line per step and day.
- 20:38Z: Lighthouse on a phone, median of 5 (run 52833516259): gold 88 and Hindi 81, silver 91 and Hindi 76, tools 100 and 100. The silver page jumped while loading (0.54); fixed on a branch. The repaired package audit found 42 published faults in 5 packages: #5403.
- 21:14Z: #5404's guard named seven Python test files that read live data; six fixed, one listed with its reason.
- 21:22Z: the verifier failed the first silver fix (it could hide the page for good, and lost the reader's place on a reload). Second design passed at 21:38Z.
- 21:45Z: #5405 failed one look test that did not allow the new report step; fixed.
- 22:12Z: trial merge of the whole queue in a scratch copy: one new test broke the rule #5395 adds; corrected before it reached a pull request.
- 22:44Z wake-up: seven pull requests green and waiting for 00:00Z (#5395, #5396, #5399, #5403, #5404, #5405, #5406); the merge cap for 12-30 is used up.
- 23:40Z wake-up: Worker price run at 23:00:27Z (52857943168) fine. First scheduled `shadow-fusion` since the silver reader's fix (52862623006): before the shop's rate time, so no request, 1 day stored; the next one, about 06:00Z, should read.
- 00:02Z on 2026-12-31 to 00:22Z: merged #5395, #5396 (v141 live 00:16Z), #5399, #5403, #5404, #5406. #5405 waits until one price run has used #5403's package versions, so a fault would have one possible cause. Silver fix opened as #5411.
- 00:33Z: #5411 failed one house rule (browser tests must refuse outside hosts); test fixed. 00:47Z: merged, v142 live 00:49Z. Measured on the live silver pages: layout shift 0.000 to 0.005 in six loads, 0.54 to 0.88 in Hindi before.
- 00:48Z: #5415 opened for GG: the shop fallback, switched off. Malabar's terms retried: "404".
- 00:58Z: #5415 green and ready for GG. Lighthouse on a phone, median of 5 (run 52873538431): gold 87 and Hindi 81, silver 96 and Hindi 87, tools 100 and 100; accessibility, best practices and search 100 on all six. The gold page's layout shift was 0.117, over the 0.1 limit: being looked at.
- 01:05Z: cause of the gold page's jump: the welcome panel opened after the page was drawn (72 px). Fixed on a branch, 0.10 to 0.12 down to 0.035; verifier started.
- 01:12Z: the merge gate refused #5417 at 573 lines; split in two. 01:24Z: first half merged.
- 01:21Z wake-up: queue matches. `Dependabot lock refresh` failed as designed (52876442025): #5285 and #5290 need a version line changed by hand in three shadow workflows. One replacement a day from 2027-01-01.
- 01:52Z: price run 52870024315 (00:24Z) used #5403's package versions and passed. Its one hidden error, "no rate yet from IBJA" before dawn, is old and #5405 fixes it.
- 01:59Z: #5418 merged (short `FOR_GG.md`; four open items I had dropped were put back, and the Worker's list of secret names was corrected).
- 02:15Z: #5419 merged after its verifier's two findings were fixed; GitHub's runners were slow and one site build failed, so it went live only at 02:45Z. Layout shift on the live gold pages then 0.018 to 0.035 in twelve loads, 0.10 to 0.12 in most loads before. Ten merges, the day's limit. #5415 rebuilt at v144 for GG.
- 03:21Z: #5415 passed all checks. Slow Hindi page traced: not the fonts first, but the chart and history table drawn before the main text. #5426 opened (local slow-phone median 5.10 to 4.48 s on `/hi/`, 3.88 to 3.24 s on `/`), with its verifier.
- 04:40Z: smaller Hindi fonts ready on a local branch.
- 04:50Z: #5426's verifier passed it with one doubt about links to a section. Measured further, that was a real fault (the Info section 700 px off on a slow phone, a reload about 200 px off): fixed and tested before any merge.
- 06:20Z: #5426 all checks passed. The silver reader's first scheduled request (run 52913249862, 06:07Z) worked; the shop had not listed a new rate yet, so the next run asks again. The change that makes nine browser tests blocking is written; its run list is completed tonight, when the last of them has 24 clean hours.
- 07:17Z: the analytics browser test failed on the bot's data PR #5437 (lint run 52920138986). My own fault of 12-30: the invented test data took a new "now" on every request, so two page loads either side of a minute change differed. Fixed in #5439 for every test that uses the helper. The data PR still merged at 07:09Z.
- 07:30Z: #5439 passed all checks, no hidden failures.
- 08:29Z: queue unchanged, no new failed runs. The laptop price job, the last workflow without the report of hidden failures, now has one on a side branch; proof run 52932818812 on the laptop worked and committed nothing. Its PR follows #5405.
- 09:40Z: queue unchanged, no new failed runs; the 08:30Z Worker run (52931760798) succeeded.
- 10:39Z: first run of the Worker's 10:30Z window: one start (10:30:25Z, run 52948400787), one new afternoon entry in the ADR 082 shadow (30 to 31), page showing the new data by 10:43Z, before the 11:30Z rate. Refreshed in time, day 1 of 7 (12-31): 4 of 4 slots. New data was merged at 23:06Z for the 22:15Z slot, 07:09Z for 06:30Z, 08:37Z for 08:30Z and 10:42Z for 10:30Z. Counts: bands 11 of 15 (look projected for 01-06), P4 8 of 20 (now projected for 01-18, not 01-13), W2 38 of 40. Preview image run 52947328507 failed only because it waits ten minutes and the runners were slow.
- 11:43Z: queue unchanged, no new failed runs; after the 10:22Z preview image failure the later runs (10:42Z) succeeded. Nothing to merge before 00:00Z (10 of 10 used).
- 12:43Z: price run 52960727108 (12:00Z) succeeded. Lint run 52962150959 (12:10Z, preview image branch) failed on the same minute-change fault of 12-30 that #5439 fixes, the second time today; #5439 now goes first at 00:00Z.
- 13:43Z: detailed report given to GG at about 13:15Z. Two omissions found while writing it: FOR_GG.md lacks the switch-on decision for the accuracy section (#5392), and still dates the P4 look 01-13 (now projected 01-18). Both go in the next docs PR.
- 14:34Z: the silver reader's second request of the day worked (run 52980872793, 14:22Z, 19:52 in India); the newest silver rate Malabar lists is still dated 12-30 or earlier, so 1 day is stored of 2. The code reads the newest dated entry, so this looks like the shop not setting a rate today. The switch-on pull request needs 7 days of readings and will be later than 01-06 if days are skipped. No new failed runs.
- 15:13Z: #5455 (P4, one test) green and eligible; waits for tomorrow's cap. ADR 090 rule and logger built, being checked by an independent reader before the rule freezes. claude-config #74 and #75 merged with main locally, selftests 626/626 and 639/639; pushing them is refused from this session, so GG pushes.
- 15:50Z: ADR 090's independent check: arithmetic right (0 mismatches in 704), wording and the test's variance corrected before the freeze; registration open as #5456, logger ready behind it. claude-config: all four branches merged with main locally, selftests pass (626, 639, 708, 646). One check on #5455 is stuck as pending at GitHub although it finished; its job was rerun.
- 16:45Z: Hindi page speed measured on GitHub's runners on copies of the site (7 runs each): 81 now, 83 with #5426, up to 87 with smaller Hindi and Latin fonts, 89 when the page also asks for its price files at once. English 89 to at least 90, Hindi silver 84 to 90. #5455 and #5456 green; five merges wait for 00:00Z.
- 17:41Z: queue matches GitHub (#5439, #5405, #5426, #5455, #5456 wait for 00:00Z); no failed runs except one of the session's own speed tests.
- 18:38Z: independent check of the smaller fonts and the early price request: one real fault (on a very slow line the page said the price was unavailable), fixed and measured; font tests now also run where no font library is installed. The analytics browser test failed 4 of the last 106 lint runs because two page loads fell in different minutes; #5439 fixes it and merges first. The nine browser tests to be made blocking: no failure in 102 runs from 2026-12-30T19:02Z to 2026-12-31T17:31Z; one more run is needed for the full 24 hours.
- 19:40Z: queue unchanged and green; the two small page fixes moved onto the current page-speed work (fix/small-page-defects-2).
- 20:41Z: queue unchanged and green. The nine browser tests now have more than 24 hours of clean runs each (107 to 119 in a row, last 53032502542), so the change that makes them blocking is ready for a pull request after #5439. Counts today: bands 12 of 15 days, P4 9 (after the US close) and 12 (after the morning rate) of 20.
- 21:02Z: #5463 opened (nine browser tests become blocking), with its run list; 643 tests that read the lint workflow pass locally. It merges after #5439.
- 21:14Z: #5463 passed every check, no hidden failures. Six merges now wait for 00:00Z.
- 21:15Z: #5464 opened (pandas 3.1.2, replaces #5285).
- 21:30Z: #5464 passed every check, no hidden failures. Seven merges wait for 00:00Z.
- 22:14Z: queue matches GitHub, seven merges wait for 00:00Z.
- 23:13Z: queue matches GitHub, no new failed runs.
- 00:02Z to 00:08Z on 2027-01-01: merged #5439, #5405, #5426, #5455 and #5456 (5 of 10 today). ADR 090's rule is on master before its first counted day, 01-02. Its daily recorder is rebuilt on master and ready for a pull request.
- 05:55Z: the laptop slept from 00:21Z to 05:38Z; the price updates ran as planned. Price run 53059357845 was the first with #5405's report: no hidden failures. #5464 (pandas 3.1.2) merged 05:40Z; run 53096635507 is the first on it: the forecast moved by exactly the new Tanishq reading (-15), range width unchanged. #5463 merged (7 of 10) after 33 more clean runs. #5481 (ADR 090 recorder) in CI; the accuracy section's switch-on is with an independent checker. Lighthouse run 53059408458 failed only on the full runner queue; its result merged later.
- 06:00Z: #5481 merged (8 of 10); the ADR 090 recorder's first run (53097446236) stored an encrypted record with 0 readings, right before 01-02. #5486 (laptop price job report) in CI. Live speed of v144 on GitHub's runner, medians of 5 (run 53095816300): gold 91, Hindi gold 83, silver 95, Hindi silver 86, tools 99, Hindi tools 93. Hindi gold needs the smaller fonts and the early price request, next on 01-02.
- 06:04Z: the accuracy section's switch-on passed its independent check (88 page loads, forecast identical on and off); two small gaps it found are fixed. Pull request follows #5486. Docs update for 01-02 written.
- 06:11Z: #5486 merged (9 of 10); #5487 (accuracy section on) opened and in CI.
- 06:24Z: #5486's first scrape (53098896081) read the price and reported no hidden failures. #5487 failed one house rule (a flag that is on must be on the shipped-on list); my miss, I had run only the section's own JavaScript test. Entry added, all 482 plain JavaScript tests pass, pushed again.
- 06:44Z: #5487 merged 06:37Z (10 of 10), v145 live; the six live pages checked in light and dark, no fault. The section stays empty until a window has 10 live days. The smaller fonts are on master's state as v146, pull request opened; it merges from 00:00Z.
- 07:20Z: price run 53104006556 published the accuracy figures: all three windows have 10 or more live days, so the section is visible at once, in both languages (checked live, light and dark). Evening 54 days, miss 128 against 128 for no change, range 41 of 54; after the morning rate 10 days, 25 against 36, 9 of 10; after the afternoon rate 10 days, 62 against 60, 10 of 10. First live check of the hourly model at 10 days: no breach in either window, it stays. Today it holds at the last rate: the world market is closed. #5494 green, #5496 (docs) in CI; the early price request (v147, 7f6ba11a) and the two small faults (v148, eba8f2c3) wait behind #5494.
- 13:36Z: GG asked why the evening forecast's live edge went. Diagnosed, report only (runs 53144896588 and 53145548667, docs/analysis/P3_LIVE_DIAGNOSIS_2027-01.md): days 1-28 11.4% better, days 29-55 13.8% worse, change -31.4 Rs a day [-58.8, -4.0]; wrong direction on large forecasts, not late issue and not the premium. Two record faults found, nothing changed: six evenings count as live without a published forecast, and the record scores a later settlement price, not what visitors saw. December's slope of 1.21 was the shadow ensemble's, corrected. GG also set: no more Hindi gold speed work after the two queued changes. pyarrow 27 pinned and tested locally (cd365d17), for a day after pandas.
- 16:23Z: #5507 (P3 diagnosis) green on ee2740b9; waits for 00:00Z with #5494 and #5496. Asked GG whether to mark the six unpublished evenings as not live; nothing changed meanwhile.
- 17:10Z: GG's three decisions on the P3 diagnosis. P4's look raised to 60 days (ADR 082 Interpretation 6, PR 5513); six unpublished evenings no longer live (PR 5514); scoring what visitors saw from 2027-01-04 (ADR 091, branch pushed, being checked). W2's look was taken at 16:42Z: adequate as written. Merges wait for the new UTC day.
- 18:50Z: GG's second set: W2 closed in #5516; daytime records built and checked (f6d71dfe), PR after the evening one; P4's three looks (#5513) held as a draft: the test passes too often on normal days (6.0-8.0%, run 53182251306), stricter boundaries put to GG; #5517 keeps look entries in the log.
- 18:45Z: #5514, #5516, #5494, #5496, #5507 all green and waiting for the new day's merge limit; #5517 still in checks; #5513 waits for GG's choice of boundaries.
- 19:45Z: queue matches GitHub. #5514, #5516 and #5517 all 14/14 green; #5513 still a draft waiting for GG's boundaries; 10 of 10 merges used, next from 00:00Z.
- 20:44Z: queue unchanged, no merges left today. Malabar silver: 1 day stored of 3 (12-30 to 01-01). No newer rate at 06:07Z and 14:22Z on 12-31, nor at 06:41Z on 01-01 (runs 52913249862, 52980872793, 53102025754). 01-01 was read only once, at 12:11 IST: the afternoon run started at 19:45Z, past midnight IST.
- 21:44Z: queue unchanged; no failed runs since 18:00Z; merging reopens at 00:00Z.
- 22:43Z: queue unchanged, all seven mergeable; the daily looks run (53211004929) finished; merging reopens at 00:00Z.
- 22:50Z: master still takes P4's look at 20 days per window (scripts/look_adr082.py, P4_DAYS_NEEDED). Counts are 9 and 12, so while #5513 is on hold the old look could run in the second half of January. A stopgap PR (no P4 look before 60 days, no boundaries) is needed if GG has not answered by 2027-01-08.
- 23:42Z: queue unchanged and mergeable; merging starts at 00:00Z with #5514.

### 2027-01-02

- 00:45Z: merged #5514, #5516, #5517, #5494 (v146 live, pages checked), #5529 (evening record scores what was shown, from 01-04; replaces #5526, closed because it still carried #5514's commits). In CI: #5530 (early price files, v147). Daytime branch feat/daytime-first-shown 060babce pushed, independent re-check running. Stacked branches are now re-made as one commit on master before their PR.
- 01:10Z: #5530 merged, v147 live and checked. #5532 (daytime forecasts, from 01-06) in CI; second independent check PASS WITH FIXES, all fixed. fix/two-page-faults 8c7bc186 (v148) ready; tools page shift 0.072 to 0.000. 6 of 10 merges used.
- 01:30Z: #5532 merged (daytime forecasts, from 01-06; the next run's forecast is unchanged) and #5533 merged (v148 live, pages checked). Live speed once, medians of 5 on GitHub's runner (run 53228704620), against v144 (run 53095816300): gold 91 to 97, Hindi gold 83 to 91 (five runs, 88 to 100), silver 95 to 96, Hindi silver 86 to 92. Hindi gold speed work ends here, as GG decided. 8 of 10 merges used; #5507 in CI, then this log. 01-03: pyarrow 27 and the P3 diagnosis option in analysis.yml.
