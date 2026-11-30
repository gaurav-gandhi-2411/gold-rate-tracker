# For GG: things only your account or decision can clear

## DO FIRST: renew `CI_HEALTH_PAT` (active since 2026-11-10; it EXPIRES 2026-12-10, 11 days from 2026-11-29; NOT renewed yet)

Last read by `token-expiry.yml` on 2026-11-29 09:26Z: `CI_HEALTH_PAT: OK, expires 2026-12-10 (11 days left)`; `CI_MERGE_PAT: OK, expires 2027-10-14 (319 days left)` (VERIFIED, run 46247406280). You also get a push at 30, 14 and 7 days before expiry. If it lapses nothing user-visible breaks: prices, the forecast, bot syncs and the freshness alarm do not use it. Only `ci-health`'s read of master's required-check list stops; since 2026-11-25 (#4084) that says so once in the ops log ("CI_HEALTH_PAT was rejected", at most one entry per 7 days) instead of failing every run, and `token-expiry.yml` pages your phone at most once a day.

Exact steps (5 minutes, any day from now to 2026-12-09; the sooner the fewer reminders):
1. Open https://github.com/settings/personal-access-tokens (GitHub > Settings > Developer settings > Personal access tokens > **Fine-grained tokens**). Click the token named `CI_HEALTH_PAT`, then **Regenerate token** (keeps its permissions; pick the longest expiration you are comfortable with). If you make a new token instead: resource owner = your account, **Only select repositories** = `gold-rate-tracker`, repository permissions **Administration: Read-only** and **Metadata: Read-only**, nothing else.
2. Copy the new token (it is shown once).
3. Open https://github.com/gaurav-gandhi-2411/gold-rate-tracker/settings/secrets/actions, click the pencil on `CI_HEALTH_PAT`, paste, **Update secret**.
4. Check: run `gh workflow run token-expiry.yml --ref master` (or tell CC to), then read its log: `CI_HEALTH_PAT: OK, expires <the new date>`.

`CI_MERGE_PAT` is the one that matters if it lapses (every data sync fails with HTTP 401 and the price stops refreshing): it expires 2027-10-14; the steps are in section 0 below. Never paste a token into a chat, an issue, a PR or a file.

Kept current by CC. Last updated 2026-11-06 (CC; items 9 and 10 applied at GG's go: check-price sync waits 30 min; the ensemble's days copy P3's flags; autonomy-window handover in `docs/HANDOVER_2026-10-27.md`). The weekly one-screen model note is `docs/MODEL_STATUS.md`.
ntfy now carries gold-price information only (2026-11-06): the daily and Monday gold summaries, the site showing a wrong or stale price, items only you can fix (token expiry, data sync token rejected), and the public price alerts. Everything else is in the ops log (`python scripts/read_ops_log.py`), summarised in the weekly report; see `docs/NOTIFICATIONS.md`.
Short on purpose: nothing is blocked on GG. Dated token renewals are in section 0; one optional check and a few
optional items follow.

## Decisions waiting for you (2026-11-25; nothing breaks while they wait)

1. ~~**ADR 076 look: the afternoon window passed.**~~ DECIDED 2026-11-29: you approved the ADR 078 design (CC implements it in stages; numbers frozen with a hash before any forward data is scored; live path only via rule v7). Nothing to do. Original note: Run 45653839030 (2026-11-25, unmodified, look day 2026-11-23): `after_afternoon_rate` passes on beta 1.0: change -22.6%, bootstrap 95% CI [-35.7, -6.3], n = 21, DM one-sided p = 0.0045, coverage 0.857 (Wilson 95% [0.654, 0.95]). Per ADR 076 point 4 the window is *eligible for an ADR 072 amendment, which is your decision* (new rule hash; the `after_us_close` question from ADR 066 must be settled there). CC did NOT promote anything and cannot. The morning window has no look yet (17 of 20 fixes). Recommendation: read the run's report (aggregates only) and decide whether to open the ADR 072 amendment; the look is final and cannot be re-run for a different answer. Deviation recorded: the look was due on Monday 2026-11-23 and was dispatched two days late (the workflow is manual); the script scores only entries logged before 00:00Z of that Monday, so the answer is the one a Monday run would have given.
2. ~~Two real price moves have no explanation on file~~ Done 2026-11-29: both are market moves (world gold in rupees -4.79% on 11-20 and -3.03% over 11-23..25), recorded with evidence in `data/price_move_explanations.json`. Nothing to do.
3. **Eight May PM rates are missing from the IBJA store (decision; nothing breaks while it waits).** `pm_*` is null on 2026-05-19..22, 05-25..27 and 05-29. IBJA published them (its archived 30-day PDF, Wayback capture 2026-06-15, carries a PM 916 rate for each); CI wrote the rows before the 17:00 IST fix and never refreshed them. Filling them adds eight AM/PM pairs to the IBJA calibration, which moves the live IBJA band's fit, so CC did not do it alone. Say "backfill the May PM rates" and CC will fill only null cells of those 8 existing rows from that PDF (never overwrite a non-null cell), measure the calibration before and after, and open the PR with the numbers; say "leave them" and nothing changes. Evidence: docs/AUTONOMY_LOG.md, "Null pm cells by date".
4. **P3 range coverage is below target on the live record (information).** Recomputed from the fold records (run 46438200716): 19 of 31 live days = 61.3%, Wilson 95% [43.8%, 76.3%]; the interval no longer contains 80%. Demotion state is still "not demoted" (its own rule). CC changed nothing. If you want the range rule revisited, that is an ADR 072 / range-method decision.

## 0. Dated token renewals (nothing to do until the date shown)

`token-expiry.yml` checks both tokens every day (scripts/check_token_expiry.py) and pages the private ntfy topic
once each at 30, 14 and 7 days before expiry, and at once if GitHub rejects one (HTTP 401). The expiry dates
below are read from GitHub's `github-authentication-token-expiration` header (VERIFIED 2026-10-15). History: the
old `CI_MERGE_PAT` expired on 2026-10-14 and the data sync (and so the page price) stopped for about 24 hours
before anyone knew; that is what this prevents.

| Token (repository secret) | Expires | Becomes active | What it does if it lapses |
|---|---|---|---|
| `CI_HEALTH_PAT` | **2026-12-10** | **2026-11-10** (you will also get the 30-day page) | `ci-health.yml` cannot read branch protection and writes "could not verify master's CI state" to the ops log every hour (no push since 2026-11-06; the run also goes red). The site and the data sync keep working. |
| `CI_MERGE_PAT` | 2027-10-14 | 2027-09-14 | Every data sync fails with HTTP 401: the price and forecast stop refreshing. |

**Renewing `CI_HEALTH_PAT` (from 2026-11-10; it expires 2026-12-10):**
1. GitHub > Settings > Developer settings > Personal access tokens > Fine-grained tokens. Open the
   `CI_HEALTH_PAT` token (it shows its permissions and expiry) and regenerate it, or make a new one: resource
   owner your account, **only** repository `gold-rate-tracker`, permission **Administration: read** (that is all
   it needs: it reads branch protection) and Metadata read, expiration the longest you are comfortable with.
2. Repository > Settings > Secrets and variables > Actions > `CI_HEALTH_PAT` > Update secret > paste the token.
3. Check: `gh workflow run token-expiry.yml --ref master`; its log shows the new expiry date (or tell CC).

**Renewing `CI_MERGE_PAT` (from 2027-09-14; it expires 2027-10-14):** the same steps with the permissions Contents
read and write, Pull requests read and write, Actions read and write, Metadata read (INFERRED from what the sync
does; copy the token's own list when you open it), the secret `CI_MERGE_PAT`, and the check
`gh workflow run check-price.yml --ref master` (a data PR should merge by itself).

## 1. One check (30 seconds; the analytics fix is live)

**Open https://gold-rate-tracker.goatcounter.com when convenient; each visit should count once, and referrers should
show where visitors came from.** (Direct visits and the installed app have no referrer; installed-app launches
show as a separate path starting `/app`.)
- A browser that already visited needs about **3 reloads** before it runs the new code (the app's service worker).
- Your Edge has "Send Do Not Track requests" on. The site now honours that again by decision, so your own
  Edge will NOT be counted. To test, turn it off under Edge Settings > Privacy > "Send Do Not Track requests"
  or use a browser without it.

## 2. Optional (nothing is blocked on these)

| # | Item | Exact steps |
|---|---|---|
| 1 | Check the Cloudflare Worker secrets for stale names | In `worker-deadman/` run `npx wrangler secret list`. The Worker's code expects `NTFY_TOPIC`, `TRIGGER_TOKEN`, `GITHUB_PR_HEALTH_PAT`, and (parked, optional) `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Delete any other name from the list. |
| 2 | Ask IBJA for written permission to publish its rate history | ADR 059: IBJA's API terms say publishing IBJA rates or history on a website needs written permission. Send IBJA a short email (the contact is on https://ibjarates.com): who you are, the product (free, no ads, plain-language gold tracker), that the page shows the latest official fix and a next-fix range built from it, and ask in writing whether this and a history chart are allowed and on what terms. The raw IBJA series is now encrypted in the repo (the metrics-history migration, #2651, is merged). |
| 3 | The 8 contested Hindi strings | All Hindi wording is LLM consensus, not native review, and it is live. `docs/HINDI_CONTESTED.md`, "START HERE" table: the 8 strings that most need a native speaker. Reply with the choices (or "keep") and CC applies them. |
| 4 | Optional: scheduled Claude shifts while you are away (autonomy spec section 1.2) | On 2026-10-22 the auto-mode classifier refused writing the wrapper script that the `GRT-Autonomy-Shift` task would run (a headless `claude -p ... --permission-mode auto` shift three times a day). Per the spec this was recorded and not worked around: no task exists, and the dated items run from GitHub Actions instead (daily digest, Monday push, T19, the look workflows). Nothing is needed. Treat the scheduled self-shift as not available: plan any future absence on GitHub Actions, proven before you leave (`docs/HANDOVER_2026-10-27.md`, "Lessons for the next absence"). |
| 5 | Optional: merge claude-config #74 (the trailer-strip hook fix) | https://github.com/gaurav-gandhi-2411/claude-config/pull/74. The hook amended local master when a commit and a branch switch ran in one command (three times on 2026-10-22/23). It now amends only a commit that command just made on the same branch. Selftest 538/538 with the fix; the old hook fails the new bug case. CC does not merge claude-config PRs. |
| 6 | Dependabot PRs | #2790 (setup-python) is closed: it would have downgraded 23 pins from v7.0.0 to v6.3.0. #2789 changes the self-hosted Tanishq scraper workflow (`setup-node`), and #2471 is a `/scraper` dependency; both need the scraper proof-run rule, so CC leaves them open. For the five `/ml` floor bumps (#2426 cryptography, #3222 setuptools, #2788 pyarrow, #3223 soupsieve, #3224 pillow), CC opens one replacement PR each that raises the floor and regenerates `ml/requirements-inference.lock`, and closes the Dependabot PR once its replacement merges. One a day at most, so the rest finish by about 2026-11-02. Nothing to do. |
| 7 | Optional: merge claude-config #75 (merge-gate gate 1b) | https://github.com/gaurav-gandhi-2411/claude-config/pull/75. #2790 passed every merge gate, because its title said "5 to 6" (an upgrade) and the downgrade showed only in the diff (`# v7.0.0` to `# v6.3.0`). `classify_semver_bump` already refuses a downgrade in a title, and gate 3b never ran (0 generated lines). The new gate 1b reads the version direction from a Dependabot PR's diff and fails if any pin goes down; it also fails if the diff cannot be fetched. Selftest 546/546; on the real patches it finds 23 downgrades in #2790 and none in #2791 or #2789. CC does not merge claude-config PRs. |
| 8 | Optional: merge claude-config #78 (let CC delete its own scratch) | https://github.com/gaurav-gandhi-2411/claude-config/pull/78 (draft). On 2026-10-30 auto mode denied CC's deletes of its own scratch (about 1 GB of throwaway test clones and verifier copies stayed on disk). A plain allow rule is unsafe: `rm -rf <scratch>/*` would also match extra arguments outside it. The PR adds a hook that allows a delete only when it is one plain command and every path resolves strictly inside the current session's own scratchpad (`%TEMP%\claude\<project>\<session>\scratchpad\`, taken from the hook's own session_id and transcript_path). It never allows another session's or another project's files. Anything else gets no opinion, so the existing guards and deny rules still decide; a hook allow cannot override a deny. Selftest 615/615, including the cases that must stay unallowed: another session's scratchpad, another project, the session folder outside `scratchpad`, paths outside, `..`, globs, chained commands, wrappers, and junctions pointing out. Subagents likely get no allow (safe; their transcript path has a different shape). It is 480 reviewable lines, over the ~400 limit, so it needs a human merge anyway. Unverified until merged: whether a hook allow also skips auto mode's own judgment. Try one scratch delete after merging. CC does not merge claude-config PRs. |

## 3. Disk space: what moves and what is big (measured 2026-11-14, CC; read-only, nothing deleted)

**The 15-50 GB swings are Docker Desktop's data disk, not this project** (the repo has no Docker files; no CC command ran docker). Evidence (VERIFIED):
- `C:\Users\gaura\AppData\Local\Docker\wsl\disk\docker_data.vhdx` is **67.46 GB**, last written 2026-11-14 06:43 IST. Docker Desktop's own logs (`Local\Docker\log`) show it ran about 06:29-06:43 IST that morning (its settings file was rewritten 06:29:40) and it is not running now (no docker process; both WSL distros Stopped).
- A dynamic virtual disk grows when containers, images or builds write and only gives space back when it is compacted or the VM trims it, so C: free drops by the growth and later rises when Docker or WSL reclaims. Mechanism for the rises is INFERRED (I did not catch a reclaim happening); the size and timestamps are measured.
- Ruled out, with numbers: the page file is 13.0 GB fixed (system-managed), current use 74-119 MB, peak 172 MB, with 15-16 GB of 31.2 GB RAM free, so no memory pressure; `hiberfil.sys` does not exist (modern standby); `swapfile.sys` is 16 MB; Windows Temp 0 GB; `SoftwareDistribution` 0.42 GB; Recycle Bin 0.77 GB; user TEMP 1.06 GB.
- Not measurable without admin (both denied): `vssadmin list shadowstorage` and `DISM /Get-ReservedStorageState` (Windows shadow copies and reserved storage).

Other large, mostly static items (candidates if you want space back): `Local\uv\cache` **43.55 GB** (657k files, 0.04 GB written in 24 h), `Local\Docker` 67.6 GB, `Local\wsl` Ubuntu `ext4.vhdx` **27.42 GB** (last written 2026-11-04), `Local\Google` 9.75 GB, `Local\ms-playwright` 3.38 GB, `Local\npm-cache` 2.14 GB.

Steps, only if you want them (each is yours; CC will not run them):
1. Space back from Docker: open Docker Desktop > Settings > Resources > Advanced, set a **Disk image size** cap, then Troubleshoot > **Clean / Purge data** only if you no longer need the images; or `docker system prune -a --volumes` (deletes unused images and volumes) then quit Docker Desktop and run in an **administrator** PowerShell: `wsl --shutdown; Optimize-VHD -Path "$env:LOCALAPPDATA\Docker\wsl\disk\docker_data.vhdx" -Mode Full` (needs the Hyper-V module; `diskpart` > `select vdisk file=...` > `compact vdisk` is the alternative).
2. `uv cache prune` (removes unused entries; safe, re-downloads on demand) or `uv cache clean` for all 43.55 GB.
3. If the Ubuntu WSL distro is not used: `wsl --unregister Ubuntu` deletes its 27.42 GB disk (irreversible; copy anything from it first).
4. To attribute future dips, note `Local\Docker\wsl\disk\docker_data.vhdx` size when the session disk guard fires: if it grew by about the dip, it is Docker.
