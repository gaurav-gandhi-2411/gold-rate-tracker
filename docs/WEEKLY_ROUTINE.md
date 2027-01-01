# Weekly routine for a CC session (no brief needed)

Run this once a week, and at the start of any session after a gap. It is a checklist, not a
report: do each step, write down what you saw (VERIFIED) and what you only reasoned (INFERRED), and
report in the `.claude/CLAUDE.md` format. Rules that always apply: never read, print or set a
secret; CC cannot read `DATA_ENC_KEY`, so the model records are read only from aggregates the
workflows publish; never upload decrypted data as an artifact or log (the repo is public); forward
days only; one merge per command, with the merge gate and
`scripts/check_required_checks_positive.py`; scripts go in files and run under `timeout` (see
`.claude/CLAUDE.md`, "Process safety"). Times below are UTC unless marked IST (IST = UTC + 5:30).

Commands are for bash; replace `$REPO` with `gaurav-gandhi-2411/gold-rate-tracker`.

## 0. Start

1. `date -u`: check today's date against the brief; never trust an old note about "today".
2. `git fetch` then `git status -sb`: main checkout is on `master`, clean. Read the newest
   `memory/project_resume_*.md` and `docs/FOR_GG.md`.
3. `git worktree list` and `gh pr list --state open`: know what is yours and what is waiting on GG.

## 1. Sync health and stale periods

After-close forecast delay (the cause of the failed clean days 12-03 and 12-04): report the median
and the worst delay and the days with no run.
`gh run list --workflow check-price.yml --limit 400 --json createdAt,event > <scratch>/runs.json`
then `python scripts/after_close_delay.py <scratch>/runs.json`. It prints UNVERIFIED (exit 1) if the
list is too short to cover 15 days; raise `--limit`, never report a number from that output.

Data on master (public, no decrypting):
- `data/cadence_metrics.json`: `price_checks.longest_gap_hours`, `open_gap_hours`,
  `median_gap_hours` over the last 7 days. The page shows "not fresh" past 8 h
  (`docs/TANISHQ_TIMED_VISITS.md`), the "Tanishq has not updated" alert (T14) is at 30 h.
  Flag: `open_gap_hours` above 8, or `longest_gap_hours` above 12.
- `data/tanishq_scrape_success_rate.json`: `success_rate` and its Wilson interval (7 days).
- `data/forecast.json`: `predicted_at` and `scraped_at` should be hours, not days, old.
- `gh run list --workflow check-price.yml --limit 15` and `--workflow ci-health.yml --limit 3`:
  the last success is recent. The GitHub cron (`37 1-22/3 * * *`) runs late or skips; a timed visit
  or a push/dispatch run covers it. A gap of several hours with no run at all is the finding.
  ci-health no longer relies on its own cron: every check-price run and every timed visit starts it
  when its last run is more than 2 h old (the cron stays as fallback). Daily proof:
  `gh run list --workflow ci-health.yml --limit 100 --json createdAt,event --jq '[.[]|.createdAt[0:10]]|group_by(.)|map({day:.[0],runs:length})'`
  lists runs per day; a day with 0 is the finding. `event` shows who started it (`schedule` or
  `workflow_dispatch`).
- Stale periods this week: compare the longest gap above with the previous week's note.
- IBJA store counts (standing data rule, 2026-11-16: **zero cells == 0**). The IBJA store is
  encrypted, so lint cannot read it; `ibja-store-counts.yml` decrypts it on CI and prints
  aggregates only (rows, zero cells, null cells by column, and the `pm_*` cells of one date).
  It runs Mondays 06:40Z and exits 1 on any zero, negative or non-finite stored rate. Read the
  latest run: `gh run list --workflow ibja-store-counts.yml --limit 2`, then
  `gh run view <id> --log | grep IBJA-STORE`. Flag: `zero_cells` above 0, or no run this week.
  Dispatch any date: `gh workflow run ibja-store-counts.yml --ref master -f date=YYYY-MM-DD`.
  Baseline 2026-11-16 (run 43777837656): 300 rows, 0 zero cells, 9 null cells in each `pm_*`
  column and none in `am_*`.
- Ops-log heartbeat (2026-11-16): `daily-digest.yml` writes one `heartbeat: alive` line a day and
  says plainly in its job summary when the ops log has been silent over 48 h. Flag: a digest run
  whose summary says `OPS LOG SILENT` or `OPS LOG UNREADABLE`, or a warning `heartbeat write NOT
  confirmed`. The ops log is read with `python scripts/read_ops_log.py --days 7`.

- Stale Dependabot PRs (GG, 2026-12-27: daily). `dependabot-lock-refresh.yml` rebuilds a stale
  `dependabot/pip/ml/*` PR on current master by itself and posts no comments. The ones it cannot rebuild
  carry a warning `needs a rebuild by hand` in the latest run:
  `gh run list --workflow dependabot-lock-refresh.yml --limit 1`, then `gh run view <id>` (warnings are
  listed at the end). For each: a new branch from master with only that floor and the refreshed lock, at
  most one a day; the Dependabot PR closes by itself once master has the version.

## 2. Timed visits and attribution

Slots (IST): 01:40, 07:30, 10:40, 11:10, 15:35, 19:50 = 20:10, 02:00, 05:10, 05:40, 10:05, 14:20 UTC.
1. `gh run list --workflow scrape-tanishq-selfhosted.yml --created ">=YYYY-MM-DD" --limit 500 --json event,status,conclusion,createdAt`
   with the date of your last check (a bare `--limit 40` stops after about 4 days and has hidden slots before).
   For each slot since your last check: a `workflow_dispatch` run created within about 2 minutes
   of the slot and `success` is on time. Anything else: `cancelled`, `failure`, a late dispatch or no
   dispatch. List every slot, none skipped.
2. Current attribution is `%LOCALAPPDATA%\gold-rate-tracker\laptop_attribution.json` (counts by
   class: `laptop_off`, `dispatched_run_cancelled`, ...). `scripts/win/tanishq_dispatch.ps1` rebuilds
   it after every visit it triggers (`scripts/laptop_attribution.py` over the laptop's event log; its
   outcome is a line in `side_tasks.log` next to it: `ATTRIBUTION exit=0`). Report its `generated_at`.
   If a session runs on another machine, or the file is older than the last slot you list, run
   `powershell -File scripts/win/tanishq_dispatch.ps1 -SideTasksOnly` (triggers no visit). The copy
   in the repo, `data/laptop_attribution.json`, is only the seed and is not refreshed any more.
   `laptop_attribution.py` counts a dispatch within 45 minutes of the slot as on time (`WINDOW_MIN`), so such
   slots do not appear in the file: list them from `tanishq_dispatch.log` instead. Classify a late slot from the
   System event log (shutdown 13 / start 12 / 1074 / 6008, use `power_events`-style queries with LOCAL times in
   `StartTime`; a UTC-kind value shifts the window by 5.5 h) and the dispatcher log; a catch-up line
   `(batch of N, led by ...)` that produced one run is the one-dispatch-per-wake behaviour (#2816).
   Event 6008's "previous shutdown at <time>" is NOT the crash time: it is the registry value
   `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Reliability\DirtyShutdownTime`, taken from Windows' last
   periodic alive stamp, so it is only a lower bound. On 2026-10-19 it read 05:26:19Z while the dispatcher
   still logged a dispatch at 05:40:13Z (GitHub run created 05:40:12Z); the crash lies between the last
   dispatcher or trace line and the next boot (05:45:30Z, Kernel-Power 41). Since #3071,
   `dispatch_trace.log` (same folder) shows the last phase each dispatcher process reached.
3. A cancelled run: read its job steps (`gh run view <id> --json jobs`) for the cause before saying
   anything (the 2026-10-09 case was the bot-PR sync step waiting out the 25-minute timeout).

## 3. Required checks and bot PRs

1. `gh api repos/$REPO/branches/master/protection/required_status_checks --jq .contexts`
   must list `lint`, `pwa-js`, `scraper-dependency-guard`. If one is missing, say so first
   (GG's saves have failed to stick before) and put the steps in `docs/FOR_GG.md`.
2. The last 10 merged bot PRs (`gh pr list --state merged --limit 10`): each head commit has
   `scraper-dependency-guard=success` (`gh api repos/$REPO/commits/<sha>/status`) and merged
   without a person. An open bot PR older than 2 hours is blocked: find which check, tell GG at once
   with the steps to remove the required check, then fix.
3. For every PR you merge: merge current master in, wait for CI on the NEW head, then
   `python scripts/check_required_checks_positive.py --pr N` and
   `python ~/.claude/scripts/merge_gate.py -PrNumber N -Repo $REPO`, then `gh pr merge N --squash`.
   Data deletion or encryption migration PRs are GG's (gate 4); everything the gate blocks goes to
   `docs/FOR_GG.md` as a READY item.

## 4. Forward scoring and MODEL_STATUS

1. `docs/MODEL_STATUS.md` ("Updated ..." line, real days scored, latest day) is rebuilt by the
   weekly-backtest workflow. If its date is older than 7 days, or a decision day since is not
   scored, dispatch `weekly-backtest.yml`:
   - at least 15 minutes after the last check-price run finished and at least 30 minutes before
     the next Tanishq slot (both workflows write `data/metrics_history.json`; two writers race);
   - never while a migration PR is open.
2. Read results from the run log and the bot PR it opens, never from decrypted files. The
   nowcast line is `nowcast shadow [G3 ...]: {...}` in the step "Score the morning-fix nowcast shadow".
3. Report P3's forward record (n, mean miss vs holding the last rate, direction, range hit) and every
   challenger's with its n. No conclusion before a challenger's first look under rule v7
   (20 forward days, `ml/promotion.py`). With fewer days say "too few to say".
4. After a `data/backtest.json` refresh, the page's "test on past days" chart should show 30 points
   (`p3_past_errors.n`).

## 5. Demotion and champion state

- `data/model_demotion_state.json` (P3) and `data/model_demotion_state__<version>.json` (any other
  model that has been live): `demoted` must be false; if true, find why (ADR 068) and say so.
- `forecast.json` -> `next_fix.champion`: `id` is `p3` unless a promotion happened;
  `data/champion_state.json` exists only after one. A `fallback` or `unreadable` flag is a finding.
- The hourly model (ADR 066) is a shadow with its own record; it is not in the pool
  (`ml.promotion.LIVE_CAPABLE`). It joins only through an ADR 072 amendment.

## 6. Open PRs, worktrees, processes

1. Close or finish every PR of yours; leave Dependabot PRs alone unless a brief says otherwise.
2. `git worktree remove` each merged worktree (check `git status` in it first). Main stays on `master`.
3. List background tasks you started (the harness lists them) and stop any still running, by id or
   PID, never by name.

## 7. Analytics glance

GoatCounter needs GG's login (checked 2026-10-10: the dashboard shows a login form, `/counter/*.json`
returns 403), so CC cannot read it. Say "not readable without GG" and keep the optional glance in
`docs/FOR_GG.md`. Do not substitute a guess.

The repo secret `GOATCOUNTER_TOKEN` exists (checked with `gh secret list`, names only). Dispatch
`gh workflow run visitors-weekly.yml` after the Monday weekly run. Since 2026-11-06 it sends NOTHING (ntfy carries
gold-price information only, and this repo's job summaries are public): it only records a status word
(`counted`, or `skipped: reason` which also goes to the ops log) and says the owner reads the visitor numbers in
GoatCounter directly. CC never reads or reports the numbers. If the secret is ever missing do not dispatch it (it
can only skip; the Monday schedule runs it anyway). `tests/test_ntfy_secret_env.py` fails if any workflow step reads
`$NTFY_TOPIC` or passes `ntfy-topic` without the secret; `tests/test_ntfy_keep_list.py` fails if anything other
than the listed gold-price and owner-only senders can reach ntfy.

**Automated.** `daily-digest.yml` sends GG the daily gold-price summary every evening and `monday-push.yml` sends
the Monday gold-price summary (rates, change, range, live accuracy, and the week's high and low) and then starts
`visitors-weekly.yml`; check-price starts each when it is due (after 14:30 UTC; Mondays after 03:30 UTC) and each
refuses to send twice in a UTC day. Their system facts (freshness, scrape rate, models, merged PRs, parked items,
dates) are in each run's job summary, not the phone. A session only checks that they ran
(`gh run list --workflow monday-push.yml --limit 2`, real step output `ntfy responded HTTP 200`).

**Every Monday, read the ops log** and put it in the weekly report: `python scripts/read_ops_log.py --days 7`.
It is one `gh api` call (under a second): every ops sender appends a JSON line to `ops_log.jsonl` on the `ops-log`
branch as it runs, and the reader prints the last N days oldest first (UTC date, workflow, `source: title -- body`).
First-week caveat: the file only covers the time since the writer went live (2026-11-07 00:36Z), so while the
window reaches back before that the command prints `NOTE: the file begins at <ts>` and the list is NOT complete
for the earlier days: add `--from-annotations` for those (say so in the report). A line that is not valid JSON is
listed raw and marked. If the file does not exist yet it says so and runs the annotation walk; any other read
failure exits 2 (say so in the report, never report "none"). `--from-annotations` forces the old walk, which reads
each workflow that can emit an ops-alert (derived from `.github/workflows/*.y*ml`) through its runs, jobs and
annotations, checks the API's `total_count` against the rows read and exits 2 naming the workflow on a mismatch
or at the 1000-run cap. Only that walk is slow (measured 2026-11-05: `--days 1` took 524 s over all workflows;
a 7-day read about an hour, so start it in the background with `timeout 4500`); with `--workflow <name>` it is
seconds for a quiet workflow. This replaces the old pushes: a stuck bot PR, a red required check, a
check-price stop, a parked branch, a worker-deadman condition now show up here, not on the phone. Anything
needing GG's click or decision is a numbered item under WAITING ON GG in the report.

**Dated outcomes and PRs that need GG's click** are no longer pushed. Record them with
`gh workflow run notify-gg.yml -f title="..." -f message="..."` (plain words, public input: no secrets, no prices
needed; it writes one ops-log entry and sends no push) and list them in the weekly report.

## 8. Dated checks coming up

Record each outcome in one plain sentence with `gh workflow run notify-gg.yml -f title="..."
-f message="..."` (a public input: no secrets; it writes an ops-log entry, no push) and put it in the weekly report.

| Date | Check | How |
|---|---|---|
| about 2026-11-04 | First look at the ensemble, roll60 and monday challengers under rule v7 | `docs/MODEL_STATUS.md` after a weekly run: each needs 20 forward days before the first look (`first_reachable` 2026-11-04 in `data/model_status_weekly.json`). |
| first qualifying Monday on or after 2026-11-16 | ADR 076 look (hourly model, beta 1.0) | Automatic since 2026-11-29: `adr076-look.yml` runs daily at 07:20Z (a dispatch is not needed, and still works); before its look day it prints counts only. The look day is the first Monday on which a window has 20 resolved fixes over 28 calendar days. When a window's look is taken the run writes ONE ops-log line `look taken: adr076:<window>` (source `dated-looks`) and a job-summary section, and a scheduled run stops once both windows are announced. Check: `python scripts/read_ops_log.py --days 7`. The afternoon look (2026-11-23, run 45653839030) is pre-announced. Final; report the outcome. |
| first qualifying Monday on or after 2026-12-14 | ADR 077 look (beta 0.5 challenger), after ADR 076's look | Automatic since 2026-11-29: `adr077-look.yml` runs daily at 07:50Z and announces a taken look once, like ADR 076's (`look taken: adr077:<window>`); a dispatch still works. Counts only until a window meets 20 fixes / 28 days and ADR 076's look of it was taken; it refuses to compute anything if the frozen rule hash changed. Final; announce the outcome. |
| about 2027-01-06 (bands) and, at the earliest, 2027-03-12, 2027-05-07 and 2027-07-16 (P4) | ADR 082 looks | Automatic: `adr082-look.yml` runs daily at 17:10Z, counts only until a look is due. When the daily summary announces one, copy the JSON after `ADR082-RESULT <look>` in that run's log to a file and run `python scripts/apply_adr082_look.py --look bands --result FILE --merge-day YYYY-MM-DD --sw-version vNNN-YYYYMMDD-name` (for P4: `--look p4-60 --result FILE`, or `p4-100`, `p4-150`; apply and merge each look before the next one is due). Commit what it wrote in one PR, with a verifier. Merge it on the `--merge-day` given, before 22:15Z (the next day's first range is issued then); on another day, run the tool again from a clean tree. A red run of `adr082-look.yml` prints no result: read its log; the next run normally takes the look. If the runs then say "look already taken" but none printed an `ADR082-RESULT` line, the entry was saved and its result lost (two API failures in a row): tell GG, and do not take the look again without their word. |
| 2027-01-16 | Delete the branch backup bundle `C:\Users\gaura\backups\gold-rate-tracker-branches-2026-10-18.bundle` (160.8 MB, 70 old local branches saved on 2026-10-18 before the cleanup) unless a branch was restored from it | First look for a restore: `git reflog --all` and the shell history for a `git fetch` from that path, and `grep -ril bundle` over the session reports. If any branch was restored, keep the bundle and move this date out by 3 months. If none, delete the file as its own command after listing it, then remove this row. |

Add the next dated check here whenever one is created, and remove it once its outcome is reported.

## 9. Close

Update the memory resume note and `docs/FOR_GG.md` (only READY items and the optional standing
ones). Report: SUMMARY, per item in full, SURPRISES AND MISTAKES, WAITING ON GG.
