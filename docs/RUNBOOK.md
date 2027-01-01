# Runbook

Operational procedures for gold-rate-tracker. For the short version (what runs by itself, GG's dated duties, the look calendar, a one-page incident guide) read [MAINTENANCE_MODE.md](MAINTENANCE_MODE.md) first.

## Table of contents

0. [Running your own copy](#running-your-own-copy) (fork setup, alerts, troubleshooting — moved here from the README)
1. [Local development setup](#local-development-setup)
2. [How to retrain](#how-to-retrain)
3. [How to roll back a bad production model](#how-to-roll-back-a-bad-production-model)
4. [How to roll back a bad forecast.json commit](#how-to-roll-back-a-bad-forecastjson-commit)
5. [How to add a new feature](#how-to-add-a-new-feature)
6. [How to investigate a CI failure](#how-to-investigate-a-ci-failure)
7. [Staleness alerts — interpretation and response](#staleness-alerts--interpretation-and-response)
8. [Manual scraper re-run](#manual-scraper-re-run)
9. [Self-hosted runner for the Tanishq scrape (optional)](#self-hosted-runner-for-the-tanishq-scrape-optional)
10. [Bug #4 — bot-sync PRs don't auto-merge (FIXED, PR #183)](#bug-4--bot-sync-prs-dont-auto-merge-fixed-2026-07-17-pr-183)
11. [Known constraints](#known-constraints)
12. [Frontend PR device-check (required)](#frontend-pr-device-check-required)
13. [Honesty-ADR audit: user-facing copy paths (required)](#honesty-adr-audit-user-facing-copy-paths-required)

---

## Running your own copy

### Setup (~15 minutes)

1. Fork / create a public repo and upload all files.
2. **Settings → Secrets and variables → Actions → New repository secret:**
   - `NTFY_TOPIC` — your OWN ntfy.sh topic (treat like a password; long & random).
3. **Actions → Check Gold Price → Run workflow** (manual trigger; wait ~2 min).
4. **Settings → Pages → Deploy from branch → `master` → `/` (root).**
5. Install the PWA: iOS Safari → Share → Add to Home Screen · Android Chrome → Install app.
6. Subscribe to alerts: install the ntfy app → **+** → enter your topic.

### Notifications (bring your own ntfy topic)

Alerts are delivered via [ntfy.sh](https://ntfy.sh) — free, no account. **Pick your own topic and keep it private:** anyone who knows a topic name can publish to it, so treat it like a password (a long random string, e.g. `gold-<yourname>-<16 random chars>`). Set it as the `NTFY_TOPIC` GitHub Actions secret and subscribe to it in the ntfy app.

Alert types: a price-move alert (describes the recent trend), a twice-daily digest, and a data-staleness warning if scraping stalls. All copy is plain-language and ASCII-safe.

### Troubleshooting

- **Prices look stale:** the page banner will say so, honestly labeled either way. A Tanishq scrape miss alone is expected (its Cloudflare block, [ADR 025](adr/025-ibja-primary-source-decision.md)) and logged as a run annotation, not a hard failure — check the latest **Check Gold Price** run in Actions. An actual alert (ntfy T9/T9_ESCALATE) only fires when *IBJA* itself hasn't published in 2+ business days — that's the genuine failure signal.
- **No notifications:** confirm `NTFY_TOPIC` has no URL prefix, you subscribed to the *exact* topic, and a price move actually occurred.
- **Scraper DOM canary issue opened:** the canary now distinguishes a Cloudflare block (logged as a warning, no alert — expected steady state) from a real DOM/selector break (alerts + opens an issue) automatically. See the rest of this runbook if one still fires.

---

## Local development setup

**Prerequisites:** Docker Desktop, Python 3.11+, Git, Anaconda (or any Python env manager).

```powershell
# 1. Clone and enter repo
git clone https://github.com/gaurav-gandhi-2411/gold-rate-tracker
cd gold-rate-tracker

# 2. Install pre-commit hooks (one-time)
pre-commit install
```

> **Local training infra retired (ADR 009/010/014/024).** `ml/requirements-train.txt`,
> `scripts/win/setup-train.ps1`, and the `make setup-train` target were removed.
> LightGBM, TFT, N-BEATS, MLflow, and the Hydra config loader (`ml/config.py`,
> `configs/`) are no longer part of this repo (see
> [ARCHITECTURE.md](ARCHITECTURE.md#retired-components)).

---

## IBJA 30-day PDF backfill (one-time setup and monthly refresh)

`data/ibja_rates.parquet` accumulates IBJA daily AM/PM rates via two paths:

1. **Live daily scrape** (`check-price.yml`, every 6h): `python -m ml.ibja append`
   appends today's rates from `ibjarates.com/` if not already present.

2. **30-day PDF backfill** (`monthly-ibja-backfill.yml`, 1st of each month):
   `python -m ml.ibja backfill` fetches the live ibjarates.com HTML, extracts
   the dynamic PDF URL (`UploadedFiles/30DaysPdf/Pdf_XXXX_timestamp.pdf`),
   downloads and parses with pdfplumber, and appends any rows not already in
   the parquet. Idempotent — re-running appends nothing if already current.

To run the backfill manually from a clean clone:

```bash
# Run once after first checkout to seed recent 30 days
python -m ml.ibja backfill

# Or trigger from the Actions tab:
# Actions → Monthly IBJA PDF Backfill → Run workflow
```

The monthly workflow also commits the updated parquet automatically. No manual
commit required for scheduled runs.

**Tier 3 deep historical backfill (deferred):** Coverage beyond 30 days requires
either the Wayback Machine PDF extraction path (103 archived ibjarates.com
snapshots 2022–2026, each with a 30-day PDF link) or a paid IBJA API subscription
(`indiagoldratesapi.com`). Decision deferred to post-PR E based on Chronos
performance. See §3.7 risks in PROGRESS.md.

---

## Regenerating the inference dependency lockfile

`ml/requirements-inference.lock` pins every transitive dependency used in CI. Regenerate it
whenever `ml/requirements.txt` changes, with the command in the lock's own header, run from the
repo root with the current lock in place:

```bash
pip install uv
uv pip compile ml/requirements.txt \
  --index-strategy unsafe-best-match \
  --output-file ml/requirements-inference.lock \
  --python-version 3.12 \
  --python-platform x86_64-pc-windows-msvc
```

- Run unchanged, this reproduces the committed lock byte for byte (verified 2026-10-29 on master
  5921fe2d): uv keeps every pin already in the output file that still satisfies the floors.
- To move one package (a floor bump), add `--upgrade-package <name>`; only that package and
  whatever it forces change.
- Do not delete the lock first: a resolve from nothing moves every pin to its newest release
  (dozens of lines on 2026-10-29), which is not a reviewable change.
- Do not add `--extra-index-url https://download.pytorch.org/whl/cpu` (this section's command
  until 2026-10-29): it turns `torch==2.13.0` into `torch==2.13.0+cpu`, which is not how the lock
  is built.
- `tests/test_runbook_lock_command.py` fails if this command and the lock header drift apart.

Commit the updated `.lock` file. The lockfile is the source of truth for `check-price.yml`;
`ml/requirements.txt` remains the human-edited input.

---

## How to retrain

> **Retired (ADR 009/010).** Local training infra retired per ADR 009/010; `requirements-train.txt` removed.
> Production forecast is naive flat-hold (ADR 012) — no retraining loop applies.
> Chronos-Bolt-Tiny is zero-shot; it is not trained locally.

---

## How to roll back a bad production model

> **Retired (ADR 009).** ONNX model promotion was retired with the neural models (ADR 009). No model artifacts exist in `models/production/`; the production forecast is naive flat-hold (ADR 012). To recover from a bad forecast output, see [How to roll back a bad forecast.json commit](#how-to-roll-back-a-bad-forecastjson-commit).

---

## How to roll back a bad forecast.json commit

`data/forecast.json` is committed by the `gold-rate-bot` CI user every 6 hours. If a forecast
commit contains bad data (e.g. NaN price, wrong karatage), roll it back without re-running CI:

```bash
# 1. Find the bad bot commit
git log --oneline data/forecast.json | head -5

# 2. Revert it (non-destructive — creates a new revert commit)
git revert <bad-commit-sha> --no-edit

# 3. Push — the live site picks up the reverted forecast.json within minutes
git push
```

If the forecast is stuck stale (>18h old), the amber banner on the site will appear automatically.
The next successful CI run will replace `forecast.json` and hide the banner.

---

## How to add a new feature

1. Add feature logic to `ml/features.py` (follow the existing pattern in `build_feature_matrix()`).
2. Add the feature name to `FEATURE_COLS` or `MACRO_FEATURE_COLS` as appropriate.
3. If the feature requires a config flag, add it to `configs/data/default.yaml`.
4. Write a unit test in `tests/test_features.py`.

> **Steps 5–6 retired (ADR 009/010).** `python -m ml.training` and the ONNX auto-promotion pipeline were retired with the neural models. The production forecast is naive flat-hold (ADR 012) — no retraining or model-promotion step applies.

---

## How to investigate a CI failure

1. Go to **Actions** tab: `https://github.com/gaurav-gandhi-2411/gold-rate-tracker/actions`
2. Find the failed run; click in.
3. Common failure points:
   - **Scraper step:** usually Tanishq's Cloudflare block (`continue-on-error: true`, logged as a `::warning` run annotation, not a hard failure — expected per ADR 025). Only look for `=== PAGE TEXT ===` in stderr and update the selector in `scraper/scrape.js` if the failure message is a selector/DOM error, not a `Cloudflare challenge page` message.
   - **Macro step:** yfinance rate-limited or ticker changed. Check `ml/macro.py` ticker list and `data/macro_cache.parquet` freshness.
   - **Run inference** (`ml.inference`): `continue-on-error: true`. Missing `data/prices.json` or fewer than 30 backtest folds → `forecast.json` written with `model_status: "insufficient_backtest_history"`. A hard crash here isn't independently alerted (T9/T9_ESCALATE watch IBJA freshness, not inference success) — check the Actions run status directly.
   - **Refit calibration** (`ml.calibration`): `continue-on-error: true`. Missing `data/ibja_rates.parquet` or fewer than 30 IBJA-Tanishq overlap pairs → refit silently skipped; stale `calibration.json` persists until data accumulates.
   - The **Run Chronos probe** step no longer exists: the model was retired (ADR 084) and its code is in `archive/chronos/`. A run log or an old cache named `chronos-bolt-tiny-*` predates that.

---

## Staleness alerts — interpretation and response

Per **ADR 025** (IBJA is the primary price source, Tanishq an opportunistic
enrichment), Tanishq's scrape failing is the *expected* steady state under its
sustained Cloudflare block and does **not** raise an alert on its own — only IBJA
itself (the primary source) failing does. You may receive ntfy.sh alerts with the
following titles. Here is what each means and what to do.

**Since 2026-11-06 ntfy carries gold-price information only** (see `docs/NOTIFICATIONS.md`). The IBJA, DOM, bot-PR,
ci-health and Worker rows below are no longer pushed: they appear in the ops log
(`python scripts/read_ops_log.py`) as `ops-alert` annotations with the same meaning, and the run still goes red.

| Alert title | Meaning | Action |
|---|---|---|
| `Gold Tracker: IBJA data stale (Nd)` (T9) | No valid IBJA reading in >= 2 business days (weekends never count) | Check `ibjarates.com` reachability and the "Append IBJA rates" step in the last CI run |
| `Gold Tracker: SUSTAINED IBJA outage (Nd)` (T9_ESCALATE) | Same gap >= 4 business days — a sustained, not transient, IBJA outage | Same as above, treat as urgent; the site has nothing fresher than a multi-day-old estimate |
| `Gold Tracker: Scraper DOM broken` | Weekly canary failed against the live Tanishq page | DOM may have changed *or* Tanishq's runner-IP block is active — check `data/prices.json` for a run of missed entries before assuming the selector broke (see [Manual scraper re-run](#manual-scraper-re-run)) |

**Pages about what visitors see (still pushed, K3): one page per incident, plus one recovery.**
`scripts/live_freshness.py` (ci-health) holds ONE site-level incident, not one per signal:

| Alert title | Meaning | Action |
|---|---|---|
| `Gold Tracker: visitors see stale data -- <signals>` | The live forecast is over 9 h old, the latest Tanishq reading over 20 h old, or there has been **no model forecast for over 9 h** (`next_fix.active` is not true: the page shows a plain "no change" range). The title lists every signal bad at that moment | Check check-price, bot PRs and Pages; for "no model forecast", read `data/forecast.json` `next_fix.reason` and `next_fix.down_since` (the start of the pause) and fix inference. A hold window (`hold_latest_fix_*` with `next_fix.active` true) is normal and never pages |
| `Gold Tracker: cannot read the live site's data` | The site's JSON could not be read (fails closed) | Check Pages and the site |
| `Gold Tracker: still stale after N h -- <signals>` | The incident is still open and something is still bad a day after its last page; sent at most once every 24 h | Same as the first page: it did not fix itself |
| `Gold Tracker: live site data is fresh again` | ONE recovery page: every signal fresh for at least 2 checks over at least 1 h | None |

A signal that goes bad while the incident is open does not page again (it is listed in the recovery
page), a signal that goes bad again inside the recovery window continues the same incident, and the
share card's `behind`/`stale` pages stay silent during it. The daily and Monday summaries also say
so in one plain sentence ("The price forecast has been paused since ..." or "... has not updated
since ...") when the forecast is paused or has stopped updating, and add nothing otherwise. Limits and
their derivation: the docstring of `scripts/live_freshness.py`.

A Tanishq-only scrape miss shows up as a `::warning` run annotation in the
"Flag scrape miss" CI step (visible in the Actions run summary) — informational
only, never a paging alert.

**Macro cache stale (CI fails with age >14d):**
The "Check macro cache age" CI step will fail the run (not `continue-on-error`) if `data/macro_status.json`
reports `cache_age_days > 14`. This blocks the forecast commit. To recover:

```bash
# Manually trigger the macro fetch
python ml/macro.py --full
git add data/macro_cache.parquet   # not committed normally; trigger via workflow instead
# Or: trigger check-price.yml manually from the Actions tab — it will re-fetch macro data
```

**Stale/estimate banner visible on site:**
`app.js::renderStaleBanner` and `renderFreshness` read `forecast.price_source` directly —
"Estimated retail price — calibrated from IBJA..." is the expected default state
whenever Tanishq hasn't confirmed within 8h (not a problem to fix). It only shows the
"Live price update unavailable" wording when IBJA itself is beyond its 14-day display
backstop — that state should be rare and, if it persists, will have already fired T9.

---

## Scheduled-trigger reliability and catch-up (added 2026-09-04)

**REMOVED 2026-09-23:** the self-triggering catch-up step described below no
longer exists in `check-price.yml`. Closing #1838 (a checkout-timing fix for
this step) was meant to retire the mechanism outright, but the code stayed
live afterward and kept firing — `data/catchup_dispatch_log.jsonl` shows it
dispatching on very close to every tick in the days before removal (GG's
decision, 2026-09-23). The section below is kept verbatim as the audit trail
for why it existed and what it did; treat every present-tense description of
it as historical, not current behavior. What this means for staleness
detection: `worker-deadman`'s dead-man's-switch (WARN=10h/ESCALATE=16h,
`data/forecast.json.predicted_at` age) is now the only backstop for a missed
tick — it was always independent of this mechanism, not layered on top of
it, so nothing is structurally uncovered. But the section below (2026-09-10
entry) documented that catch-up was actively absorbing gaps *before* they
reached that threshold — with it gone, expect the WARN/ESCALATE channel to
fire somewhat more often than the pre-removal baseline until/unless the
underlying scheduler-delay platform issue itself improves. Watch it, don't
assume the margin discussed below still holds unchanged.

`check-price.yml`'s scheduled-trigger miss rate stepped from 0.0% (152/152
expected 3h slots fired cleanly across 39 clean days) to 18.5%+ starting
**2026-08-27T00:15 UTC** and has stayed elevated since. This is a
**GitHub-platform-side incident, not a defect in this repo**:
[githubstatus.com's incident report](https://githubstatus.com/incidents/kz4khcgdsfdv)
for 2026-08-26 15:02 UTC – 2026-08-27 01:00 UTC (recovery) describes
"saturation of writes to the database primary used by the service processing
triggers for Actions workflows" with "downstream throttles set ~10% too
high to protect the system" — our step-change timestamp falls inside that
recovery window. Corroborated cross-repo: `gg-portfolio`'s `chat-canary.yml`
(unrelated repo, unrelated code, every-6h cron) shows the identical
0.6%→17.1% miss-rate step at the same point, ruling out any repo-specific
cause (no `.github/` change, no runner re-registration, no Actions-minutes
quota — this repo is public, so minutes are unlimited and billing net cost
is $0 regardless of usage).

Since the drop is platform-side and may not fully recover, `check-price.yml`
includes a **self-triggering catch-up** step (`Detect missed cadence and
self-trigger catch-up`, runs immediately after checkout): if the last
committed `data/forecast.json.predicted_at` is >= 4h old, it dispatches one
extra `workflow_dispatch` run via the REST API
(`gh workflow run check-price.yml -f catchup=true`) instead of passively
waiting up to 3h for the next scheduled tick, which carries the same drop
probability. The `catchup=true` input on the dispatched run prevents it
from re-triggering again, bounding this to one extra run per detected gap.

**What this does not fix:** IBJA and Tanishq only expose their *current*
reading, not a historical lookback — so a genuinely missed window's price is
never recoverable after the fact, catch-up or not. It also does not reduce
the underlying platform miss rate; it only shortens how long the site stays
stale once a run *does* fire and observes the gap.

### Recovered on miss rate, not on latency — re-measured 2026-09-10, prior "WORSENED AGAIN" figures RETRACTED (AC2, production audit 2026-09-10)

The miss rate above did recover to near-0% by 2026-08-30 (measured on the
control workflows `shadow-fusion.yml`/`render-smoke.yml`, which share no
code with `check-price.yml`). But miss rate only asks "did a run happen
somewhere in the 6h window" — it cannot see how *late* within that window
the run landed. Re-measuring with a delay-vs-nominal-slot metric found the
recovery was one-dimensional: pre-incident median fire delay was
51–134 minutes (two different clean weeks); as of the 2026-09-05 audit it
was a *consistent* 245–288 minutes (~4.1–4.8h) every day, corroborated on
two independent workflows.

**CORRECTION (2026-09-10, later the same day as the AB3 entry below):** an
independent re-measurement, controlling explicitly for two known analysis
bugs (a window-matching bug that could let one late run's timestamp
cascade into inflating later slots, and a run-fetch that must paginate
fully and filter to `event=schedule` rather than pulling only the most
recent N runs, which unrelated trigger types can crowd out), found the
AB3 entry's headline numbers (242.5→618.6min median, a claimed ~2.5x
platform-wide degradation) **do not reproduce** and are retracted. The
re-measurement's own p90 *fell* slightly post-09-07 (309.6→300.1min) —
a real, sustained ~2.5x median degradation cannot coexist with a falling
p90 in the same data; that internal inconsistency is what flagged AB3's
figures as wrong rather than as a genuine worsening. Corrected pooled
figures, same three workflows/two repos, fully paginated, `event=schedule`
filtered:

| Window | n (pooled, 3 workflows) | Median delay | p90 | Max |
|---|---|---|---|---|
| 2026-08-29 → 09-07 | — | 225.3min (~3.8h) | 309.6min | 443.7min |
| 2026-09-07 → 09-10 | — | 236.2min (~3.9h) | 300.1min | 371.0min |

This is a modest, not a step-change, shift — the "WORSENED AGAIN...2.5x"
framing below is retracted along with the "two most recent scheduled ticks
show as outright misses on all three workflows simultaneously" claim; that
specific reproduction was not found. What IS real and reproducible: every
day 2026-09-07 through 09-10, the ~06:00 UTC scheduled tick specifically
runs 296–371min late across all three workflows simultaneously, while
other same-day ticks for the same workflows sit near baseline
(~150–260min). This reads as an hour-of-day-specific contention pattern,
not a uniform platform-wide slowdown — see the production audit's AD1
findings for how far back this extends and whether a cron-hour shift is
warranted.

The retracted AB3 entry is left below, struck through in spirit but kept
verbatim for the audit trail (rule: honest documentation names what didn't
work, not just what shipped) rather than deleted:

<details>
<summary>Retracted 2026-09-10 (AB3 entry, superseded by the correction above)</summary>

**That number is now 5 days stale and understates current reality by
roughly 2.5x.** Re-measured 2026-09-10 across THREE independent scheduled
workflows spanning TWO repos — `shadow-fusion.yml`, `render-smoke.yml`
(this repo) and `chat-canary.yml` (`gg-portfolio`, cross-account control,
same methodology as the original 2026-08-27 incident's cross-repo check) —
using the actual `createdAt` of every `schedule`-event run against its
nominal cron slot, trailing 7 days:

| Window | n (pooled, 3 workflows) | Median delay | p90 | Max |
|---|---|---|---|---|
| Before 2026-09-07 09:00 UTC | 48 | 242.5min (~4.0h) | 297.5min | 386.3min |
| From 2026-09-07 09:00 UTC onward | 30 | 618.6min (~10.3h) | 661.3min | 674.3min |

The step change lands at the same point (2026-09-07, ~06:00–12:00 UTC) on
all three workflows independently — not a code change in this repo (two of
the three workflows share no code with each other or with
`check-price.yml`; the third is a different repo entirely). **Additionally:
the two most recent scheduled ticks (the trailing ~12h as of 2026-09-10
09:00 UTC) show as outright misses on all three workflows simultaneously**
— a synchronized triple-miss this recent has not been previously documented
in this file. Searched githubstatus.com for a corroborating incident report
(the 2026-08-27 incident had one); found none as of this writing — either
unlisted/lower-severity, or not yet posted. Treat as **platform-side,
unconfirmed cause**, not "confirmed platform incident" the way 2026-08-27
was.

</details>

**Does this affect what users actually see?** Less than the raw numbers
above suggest. `data/cadence_metrics.json`'s top-level fields (what
`ml/cadence_digest.py` surfaces; the page and README now use its `price_checks` block, the gaps between
successful Tanishq readings, since 2026-10-09) measure the gap between
*successful data commits*, which `check-price.yml`'s own self-triggering
catch-up (4h threshold, above) actively protects — re-measured directly
from `data/run_cadence_log.jsonl`'s trailing 7 days as of 2026-09-10:
n=38, median 4.59h, p90 6.74h, p95 6.88h, max 7.93h — flat-to-slightly-better
than the 2026-09-04 snapshot (median 4.83h, p90 7.35h) baked into PR #1406
(open, GG reviewing). **#1406's numbers are not stale in the direction that
matters** — the catch-up mechanism is absorbing the platform-side
degradation before it reaches the commit-gap metric users see, for now. The
dead-man's-switch WARN=10h threshold (600min) also has real margin against
the current p90 (6.74h ≈ 404min) — not in danger of false-firing from this
specific degradation today, but the margin has compressed as the underlying
platform delay has grown, and the catch-up mechanism has no headroom
guarantee if platform delay keeps climbing. Watch, don't ignore.

**Miss rate alone is structurally blind to this** and should not be quoted
on its own as evidence of health; pair it with a delay/gap distribution, or
don't quote it. Same lesson as 2026-09-04, restated because the platform
regressed again three days after this file last said "recovered."

### Threshold ladder — DECIDED: Option C, merged #1403 (Y1, audit 2026-09-05)

**GG decided.** Option C (condition/event split) was merged into
`worker-deadman/src/deadman.mjs` in PR #1403 (2026-09-05) — the table below
is a historical record of the three priced alternatives GG chose between,
not an open decision. `WARN_THRESHOLD_HOURS=10` / `ESCALATE_THRESHOLD_HOURS=16`
are what **master** carries today (AA1 audit, 2026-09-10, re-read directly
from `worker-deadman/src/deadman.mjs` and confirmed against #1403's own PR
body — "Option C is the current diff in this PR"). The weekly non-paging
digest for the condition band (`ml/cadence_digest.py`) is also merged and
confirmed **live**, not just designed: wired into `weekly-backtest.yml`'s
Sunday 02:00 UTC cron, reads `data/cadence_metrics.json`, posts to ntfy.

**Master is not the same claim as deployed.** The Cloudflare Worker only
picks up a code change on an explicit `wrangler deploy` — merging to master
does not redeploy it (see "Dead-man's switch" section below for the last
known deploy-vs-master gap, and the exact command to check current deployed
state before trusting these numbers describe production).

`check-price.yml`'s catch-up threshold stays at 4h (~1.3x the 3h promise,
deliberately below every WARN option below so the free, silent self-heal
always gets first chance). All three options below were anchored to the
same underlying data: `data/run_cadence_log.jsonl`'s gap-between-
successful-commits log, 7-day window n=36 (median 4.62h, p90 7.06h, p95
7.55h, p99 8.12h, max 8.18h) and 14-day window n=59 (median 4.24h, p90
7.52h, p95 8.40h, p99 11.19h, max 12.18h — the wider window still carries
some of the genuine Aug-27 incident tail).

| # | Design | Thresholds | Anchor | Pages/month (projected) | First-page delay | Known failure mode |
|---|---|---|---|---|---|---|
| A | 3h-anchored 2-tier (this PR's original content, X1d) | WARN=6h / ESCALATE=12h | 2x / 4x the 3h product promise | ~34 (21.4% of a 28-gap sample exceed 6h) | ~6.5h (WARN + 30min cron) | Pages on ordinary platform slowness until the channel gets muted — a control that stops reporting |
| B | measured-anchored 2-tier (X1d, reverted V1 attempt) | WARN≈9h / ESCALATE=10h | Current gap distribution directly | ~0 in-sample | ~9.5h | Self-referential ratchet: recalibrates every time the platform degrades, so degradation becomes the new "normal" forever — the same mistake that produced the original too-loose 6h catch-up threshold |
| **C** | **condition/event split (Y1, this PR's current content)** | **WARN=10h / ESCALATE=16h** | **Gap distribution's own p95/p99 — a level normal cycles do not reach** | **0 false pages (0/36 over 7 days; 2/59 over 14 days, both the genuine Aug-27 incident, not false alarms)** | **~10.5h** | **Condition band (gaps 3h–10h, ~63% of all gaps over 14 days) is not silently dropped — routed to a weekly non-paging digest, `ml/cadence_digest.py`** |

Option A pages on the CONDITION (platform slower than promised — account-
wide, unfixable from this repo, already disclosed on the page) as if it
were the EVENT (the pipeline has stopped — actionable, what a page is for).
Option B avoids that but by re-deriving the boundary from whatever the
platform currently looks like, which stops being an alert about the
promise and starts being an alert about today's incident — a weaker,
self-erasing signal. Option C is the only one of the three that separates
the two: WARN/ESCALATE fire on the EVENT only (anchored to where normal
cycles top out, not to the promise or to a rolling number), and the
CONDITION band gets a non-paging weekly summary instead of either silence
or a page.

**Detection-delay vs. the dead-man's-switch's own coverage (Y1c):** Option
C's ~10.5h first-page delay is checked against this repo's worst documented
real incident (12h+, the event that motivated T9_ESCALATE and the #1351
self-hosted-runner split) — a genuine improvement, not a regression traded
for fewer pages. It is also checked against the Tanishq-silence channel's
own WARN=48h: the two channels must not both be tuned loose in the same
band, and 10.5h vs. 48h leaves a wide margin between them.

If none of these three page rates is acceptable, the honest fix is
changing what the page promises users (already done once — see the
injected-cadence-metric fix, `i18n.js`'s `firstVisitText`/`footerBody`,
`README.md`'s median-gap marker — both render the real measured cadence
now, not a fixed "3 hours" claim), not silently raising the alarm threshold
until it stops firing. The 3h cron itself is a separate, bigger decision
(would mean admitting the *system*, not just the on-page copy, no longer
targets 3h) and is left alone here.

---

## Manual scraper re-run

To re-scrape outside the 6-hour schedule (e.g. after fixing a broken selector):

1. Go to **Actions** → **Check Gold Price** → **Run workflow** (top-right button).
2. This triggers the full pipeline: scrape → macro → forecast → commit.

To test the scraper locally:

```bash
cd scraper
npm ci
npx playwright install chromium
node scrape.js          # prints JSON to stdout; non-zero exit = failure
node --test test_scrape.js   # fixture-based DOM tests
```

If the selector is broken, open the Tanishq gold rate page, inspect
`span.goldpurity-rate[data-goldrate22kt]`, and update the selector in `scraper/scrape.js`.
Then update `tests/fixtures/tanishq_sample.html` with the new page structure and update the
expected values in `scraper/test_scrape.js`.

> **Scraper DOM canary issues (#113/#114-style):** the weekly `scraper-canary.yml` runs the
> live scrape on a GitHub runner IP, which Tanishq's CDN frequently blocks — so a canary
> failure usually means "runner IP blocked", NOT "DOM changed". Before assuming the selector
> broke, check whether `data/prices.json` has a run of missed entries around the same time
> (an IP block affects every run, not one DOM change) — if recent readings are otherwise
> intact and only the canary run failed, the DOM is fine and the canary issue can be closed.

---

## Self-hosted runner for the Tanishq scrape (optional)

`scrape-tanishq-selfhosted` in `scrape-tanishq-selfhosted.yml` (its own workflow file since
audit 2026-09 — previously lived inside `check-price.yml`, see "Why this job has its own
workflow file" below) runs the exact same `scraper/scrape.js` as
before, just on a `runs-on: [self-hosted, tanishq-scraper]` runner instead of `ubuntu-latest`
— Tanishq's WAF blocks GitHub-hosted (datacenter) IPs but not residential ones (confirmed
2026-07-23). No proxies, IP rotation, fingerprint spoofing, or CAPTCHA solving — same code,
same headers, different network origin. **This is entirely optional.** With no runner
registered, that job just sits `queued` forever (harmless — see "Graceful degradation" below)
and the site runs exactly as it does today: IBJA-calibrated → fusion-consensus → last-known.

### Security — read this before registering anything

This repo is **public**. GitHub's own guidance is blunt: **do not use self-hosted runners on
public repositories** unless you understand and accept the risk, because a self-hosted runner
executes workflow `run:` steps as native OS processes on whatever machine it's installed on —
not sandboxed, not scoped by `GITHUB_TOKEN` permissions (those only limit GitHub API access,
not what shell commands can do on the host). The realistic attack path: someone forks this
repo, opens a PR that adds or edits a workflow file to target a self-hosted runner, and if
that PR's workflow run is ever approved, its code executes on the runner's host machine.

What's already in our favor, checked 2026-07-23:
- Zero other collaborators — only `gaurav-gandhi-2411` has write access.
- `default_workflow_permissions: read` — the auto-issued `GITHUB_TOKEN` can't push/write via
  the API even if a workflow did run (doesn't limit host-level shell access, see above).
- Neither `lint.yml` nor `scraper-canary.yml` (the only two `pull_request`-triggered
  workflows) reference `self-hosted` today, and this job lives only in
  `scrape-tanishq-selfhosted.yml`, which never triggers on `pull_request` at all.

What you must do / verify yourself:
- **GitHub Settings → Actions → General → Fork pull request workflows from outside
  collaborators** — set this to **"Require approval for all outside collaborators"** (the
  strictest option; not the default). This is the actual load-bearing control, not the
  `tanishq-scraper` label — a runner's extra labels don't stop a broader `runs-on:
  self-hosted` job elsewhere from matching it.
- **Never approve a workflow run from an unfamiliar contributor** without reading exactly what
  it does first. If in doubt, don't approve it.
- **Don't run this on your primary machine if you can avoid it.** A spare device (old laptop,
  Raspberry Pi, a cheap mini PC) or a dedicated low-privilege Windows user account / VM
  contains the blast radius if something does go wrong. If it must be your primary machine, at
  minimum run the service under a separate, non-admin Windows user account with no access to
  your other files/credentials.

If any of this changes your risk calculus, the safe fallback is simply: don't register a
runner. Nothing else in the pipeline depends on it.

### Setup (Windows)

1. **GitHub → this repo → Settings → Actions → Runners → New self-hosted runner.**
2. Choose **Windows**, **x64**. GitHub shows a page of commands generated for you, including a
   one-time registration token (expires in ~1 hour — if it expires, just reopen this page for
   a fresh one). Run them in PowerShell on the machine that will host the runner, in a
   dedicated folder (e.g. `C:\actions-runner`), e.g.:
   ```powershell
   mkdir C:\actions-runner ; cd C:\actions-runner
   Invoke-WebRequest -Uri https://github.com/actions/runner/releases/download/vX.X.X/actions-runner-win-x64-X.X.X.zip -OutFile actions-runner.zip
   Expand-Archive -Path actions-runner.zip -DestinationPath .
   ./config.cmd --url https://github.com/gaurav-gandhi-2411/gold-rate-tracker --token <TOKEN_FROM_GITHUB_UI>
   ```
   (Use the exact URL/version/token GitHub's own setup page shows you — they're generated
   per-repo and change over time; don't reuse the example above verbatim.)
3. When `config.cmd` asks for a runner name, accept the default or name it something
   recognizable (e.g. `gg-home-tanishq`).
4. **Labels:** when prompted (or via `./config.cmd --labels tanishq-scraper` if not prompted),
   add the custom label `tanishq-scraper` — this is what `runs-on: [self-hosted,
   tanishq-scraper]` in `scrape-tanishq-selfhosted.yml` targets. (Per the security section above: this
   scopes *this job* to need that label, it does not stop some other job from targeting the
   runner via a bare `self-hosted` request — the fork-approval setting is what actually
   matters.)
5. **Run as a service** so it survives reboots and doesn't need a logged-in session open:
   ```powershell
   ./svc.cmd install
   ./svc.cmd start
   ```
   Check status any time with `./svc.cmd status`. To stop it (e.g. before travel, or just to
   pause it): `./svc.cmd stop`. The workflow degrades gracefully with it stopped — nothing to
   clean up on the GitHub side, the job just queues and eventually auto-cancels.
6. Verify registration: **Settings → Actions → Runners** should show it as **Idle**. Or from
   the CLI: `gh api repos/gaurav-gandhi-2411/gold-rate-tracker/actions/runners`.

### Graceful degradation (verified 2026-07-23)

With zero runners registered, `scrape-tanishq-selfhosted` sits `queued` (GitHub auto-cancels a
job that never gets picked up after 24h — not before). Confirmed live: dispatched
`check-price.yml` with no runner registered (run 29997874748), and the `check` job (macro →
drift → inference → commentary → IBJA → calibration → Chronos probe → notifications → metrics
→ feature_store) ran to completion normally while the self-hosted job stayed queued the entire
time — confirmed via `Forecast written: Rs.13466...` and `No alerts to send this cycle.` in
that run's own logs.

If you stop the runner mid-travel and forget to restart it for weeks, worst case: Tanishq
enrichment silently stops landing, and the site keeps serving IBJA-calibrated /
fusion-consensus estimates exactly as it already does today. No alert fires for this
specifically (T9/T11 alert on IBJA/fusion-tier health, not on "did the optional Tanishq
enrichment run this cycle") — that's a deliberate, honest choice: an idle self-hosted runner
isn't a system failure, it's just "enrichment currently unavailable," which is already the
system's normal, expected steady state per ADR 025.

### Why this job has its own workflow file (audit 2026-09)

The "share no `needs:`, no shared concurrency group" design above was NOT sufficient to stop
this job from delaying `check-price.yml`'s own scheduling — measured, not assumed. Over a
6.93-day post-#1222 window, 28 of 55 expected `check-price.yml` scheduled ticks (50.9%) created
no run at all; cross-referencing each missed tick's exact timestamp against the prior run's
per-job completion times, 14 of those 28 (50.0%) coincided with a PRIOR `check-price.yml` run
whose `scrape-tanishq-selfhosted` job was still sitting non-completed at that exact moment.
`timeout-minutes: 25` on that job did **not** bound this — GitHub Actions only starts a job's
timeout clock once a runner actually picks the job up and starts executing it; a job `queued`
with no runner available accrues zero timeout-minutes clock time regardless of how long it
waits (confirmed from the job's own recorded duration distribution: median 5.4min across 30
runs, but the 8 `cancelled`-conclusion runs — all genuinely stuck in queue, not slow execution
— ranged 2.31h to 5.94h, 6 of them past the 3h mark). A GitHub Actions workflow **run** stays
non-`completed` until every one of its jobs finishes, independent of `needs:` or per-job
`concurrency:` — so co-locating this job in `check-price.yml` meant it could hold that run open
for hours, and the next scheduled trigger for the same workflow does not reliably fire while a
prior run of it is still open.

**Fix (`fix/selfhosted-job-cannot-block-schedule`):** this job moved into its own workflow file,
`scrape-tanishq-selfhosted.yml`, with its own independent 3h cron. `check-price.yml`'s `check`
job now always completes in minutes and can never again share an open workflow run with this
job, no matter how long a self-hosted runner outage lasts. The 24h auto-cancel / graceful-
degradation story above is unchanged in substance — it's now scoped to
`scrape-tanishq-selfhosted.yml`'s own next tick, not `check-price.yml`'s.

### Self-hosted runner reliability — the "online but jobs keep failing" gap (T12)

The graceful-degradation story above only covers a runner with **no jobs starting at all**
(queued, then auto-cancelled after 24h). It does not cover a runner that **is** picking up jobs
and they keep genuinely failing — a distinct failure mode with different implications (something
is actively broken on the host, not just paused) that had no detection until T12
(`ml/notifications.py`) was added.

**Incident, 2026-07-26 to 2026-07-30:** the runner host went to sleep/powered off for ~4 days
(confirmed via the Windows `Kernel-Power` event log — no sleep/resume events logged in that
window at all, versus the usual hourly Modern Standby cycling). When it came back online, the
first `scrape-tanishq-selfhosted` checkouts hit transient connection resets mid-fetch (`RPC
failed; curl 18/56`, `early EOF`) — plausibly Modern Standby's throttled background networking
still settling, though not confirmed. A reset mid-fetch left the local `.git` unable to resolve
`HEAD` (`ambiguous argument 'HEAD'`), which forces `actions/checkout` into its "delete and
recreate" fallback on every subsequent run (~8min instead of ~seconds) — eating most of the job's
time budget and making a second network hiccup within the same run far more likely. Net effect:
every run failed for 4 days straight while `gh api .../actions/runners` still reported the runner
`status: online` throughout, and nothing surfaced it.

**Fix:**
- `scrape-tanishq-selfhosted`'s final step (`Commit Tanishq reading and record job health`,
  `if: always()`) now writes `data/tanishq_selfhosted_health.json` — a `consecutive_job_failures`
  counter, incremented whenever `steps.scrape.outcome != 'success'` (covering checkout/npm/
  playwright/scrape failures alike) and reset to 0 on success. It commits via the same
  `bot/tanishq-selfhosted-sync` PR path as the price reading itself.
- **T12** (`ml/notifications.py::_check_t12_selfhosted_runner`) fires once per IST day when that
  counter reaches 2 (was 3 until 2026-10-03; with the 6-visit schedule 3 meant 12-14 h) — meaning
  the runner genuinely executed and failed 2 times in a row, not "no runner available." Read via
  `compute_selfhosted_consecutive_failures()`. A run whose setup failed (npm ci, Playwright install)
  is logged as `setup_failed` and counts.
- `timeout-minutes` bumped 20 → 25 to give the recreate-fallback path enough headroom to not get
  cancelled purely on timing when the host has just woken from an extended outage.

The queued-forever / no-runner case above is **unchanged and still intentionally silent** — T12
is scoped narrowly to "job started and failed," so a runner you've deliberately paused for travel
still degrades exactly as documented, with no false alarm.

### Tanishq has not updated — the runner-offline gap (T14)

T12 stays silent when the self-hosted runner is off, asleep or paused (no job starts, so no
failure is counted). GG decision 4b (2026-09-25) closes that gap on the GitHub side:

- **T14** (`ml/notifications.py::_check_t14_tanishq_silent`) runs in `check-price.yml` on
  `ubuntu-latest`, so it needs nothing from the self-hosted runner. It reads only
  `data/prices.json`: the age of the newest **real** Tanishq row (IBJA-derived rows never
  count), in hours that do **not** fall on a Sunday (IST). It fires at **30 h**, once per IST day,
  to the OPS topic. Tanishq switched off in `config/retailers.json` means no T14 (a takedown is
  deliberate silence).
- **Why 30 h** (re-derived 2026-09-26 for the 3a mixed schedule, `docs/TANISHQ_TIMED_VISITS.md`
  section 10). Every successful visit appends a row, even when the rate is unchanged, so the age
  is "time since the last successful visit".
  - Visits are at 01:40, 07:30, 10:40, 11:10, 15:35 and 19:50 IST. With every visit on time, the
    longest gap is 5.8 h.
  - 38% of visits find no runner (measured). Treating those misses as independent (an
    assumption), a simulation of 20,000 weeks gives about **one false alert per 65 weeks at
    30 h**. The old 10:00–12:30 schedule at 30 h gave about one per 54 weeks.
  - 24 h would give about one false alert per 7 weeks.
  - A real outage right after a visit alerts 30 non-Sunday hours later, the same as before.
  - Sundays are still excluded, so a normal weekend never alerts.
- **What to do:** check the runner host, the recent `scrape-tanishq-selfhosted` runs and the
  `bot/tanishq-selfhosted-sync` PR, in that order. `check-price.yml` itself is subject to
  GitHub's cron lateness (median ~2 h, see PR #2078), so T14 lands up to that much after 30 h.

### Public price data after E1 (GG decision 4c)

- `data/ibja_derived_prices.json` — the trend chart's series: `{"timestamp", "22k"}` per IBJA
  publishing day, 22K = IBJA pm_916 × frozen calibration. Built every `check-price.yml` run by
  `scripts/build_ibja_derived_prices.py --public-out`; the page labels it as our estimate.
- `data/prices.json`, once #2075's migration encrypts the raw history, must keep public only the
  real Tanishq rows the change since the previous day needs (fields `timestamp`, `22k`, `24k`, `18k`, `source`):
  every row on the newest reading's IST day plus the last row before that day — at most 7 rows
  at 6 visits a day. `tests/test_hero_display_state.js` ("public Tanishq set") proves the page's
  change is identical on that set and on the full history.
- `data/wait_or_buy_today.json` carries no IBJA level: `price_t`, `range.lo` and `range.hi` are
  dropped (`price_t = range.lo − range.lo_rs` exactly); page_v2 reads only `horizons.<N>.sentence`.

### Feature-store rows arriving but not usable — the T10 blind spot (T13)

**Incident, 2026-06-07 to 2026-08-05 (~8 weeks, undetected):** `ml.feature_store.append_snapshot`
kept exactly one row per IST calendar day, first-writer-wins. Because check-price.yml runs 8x/day
and IBJA only publishes once (~17:00 IST), the run that first crossed IST midnight (~00:40–02:30
IST) routinely captured *before* that day's IBJA publish and permanently locked in the prior day's
close for that `as_of_date` — every later same-day run, which *would* have had the fresh reading,
was silently a no-op. T10 (raw capture-gap alert) stayed green the entire time: a row landed every
day, on schedule. What T10 cannot see is whether that row is *usable* — `ml.direction.dataset`
excludes any row where `ibja_pm_916_asof_date < as_of_date` as a leakage guard, so every one of
these rows was silently dropped from the direction-model training set. The dataset was frozen at
n=113 (93 h1 folds) for the whole window while the raw parquet grew normally underneath it.

**Fix:**
- `ml.feature_store.append_snapshot` now allows one same-day *upgrade*: if the stored row's IBJA
  reading predates `as_of_date` and a later same-day capture has the genuine same-day reading, the
  row is replaced (never downgraded). See its docstring for the full mechanism.
- `ml.feature_store_backfill.repair_stale_ibja` fixed the 38 (of 51) already-affected historical
  rows that had a genuine same-day IBJA publish available in `ibja_rates.parquet` — a pure
  same-repo join repair, not a re-fetch of revised data (IBJA's own capture job was never broken;
  only the feature-store join was). The remaining rows were genuine non-trading days (weekends) or
  not-yet-published — correctly excluded, not a bug.
- **T13** (`ml/notifications.py::_check_t13_usable_snapshot_stall`) fires once per IST day when the
  most recent *usable* (same-day-IBJA) snapshot is >= 2 **weekdays** behind (Mon-Fri days since it,
  today excluded; IBJA publishes nothing on weekends, so calendar days made it fire every Sunday and
  Monday — fixed 2026-09-21), independent of T10 —
  read via `compute_usable_snapshot_gap_days()`. T10 answers "did a row land"; T13 answers "is the
  dataset actually growing." Neither implies the other.

### Removing it later

Stop the service (`./svc.cmd stop`), unregister (`./config.cmd remove --token
<REMOVAL_TOKEN_FROM_GITHUB_UI>`), then delete the folder. The workflow needs no changes — it
already tolerates zero runners being registered.

---

## Rolling scrape-success-rate metric (H3, added 2026-08-28)

README's Tanishq-access claim used to be hand-typed prose ("blocks automated access
most of the time") — now driven by `data/tanishq_scrape_success_rate.json`
(`ml.scrape_metrics`, injected via `scripts/inject_metrics.py`, same mechanism as
#1228). Source data: `data/tanishq_scrape_outcomes.jsonl`, one append-only record
per `scrape-tanishq-selfhosted` run (`{timestamp, outcome, fetch_method}`), written
by that job's own health-recording step — `fetch_method` is read from a stderr
capture of `scraper/scrape.js`'s existing `[scraper] fetch_method=` log line, kept
deliberately out of `prices.json`'s own schema (see the step's in-line comment for
why). The `check` job computes the rolling 7-day rate from that log on its normal
schedule; no dependency between the two jobs beyond both reading/writing files on
`master`, same pattern already used for `prices.json` itself.

Measured 2026-08-28 (n=52, 7-day window): **100% overall success, but 0% via the
plain-HTTP requests path — every single successful scrape went through the
Playwright fallback.** Tanishq's WAF still blocks the cheap path outright; it just
doesn't block the residential-IP-plus-real-browser path. Worth knowing before
"just try the requests path first" gets re-proposed as an optimization — it's
already tried first (Phi24), and currently never wins.

---

## Cloudflare Worker (retired 2026-07-16)

A Cloudflare Worker (`gold-rate-tanishq-worker`) ran 2026-06-13–2026-06-25 as a clean-IP
fetch path, dispatching the pipeline via `repository_dispatch`. It went silent on
2026-06-25 when Tanishq extended its Cloudflare bot-protection challenge to Workers
egress (confirmed via `wrangler dev --remote` reproduction: `403` + "Just a moment..."
challenge on the exact production fetch). Cron, deploy, and the GitHub PAT were all
healthy — the block was on Tanishq's side and not fixable client-side. The Worker, its
GitHub PAT (`gold-rate-tracker-worker-dispatch`), the `repository_dispatch` CI trigger,
and the in-CI dispatch-payload validator were all removed rather than left running in a
permanently degraded state. The scheduled in-CI Playwright scrape + IBJA estimate floor
are now the sole ingestion path (see [docs/CLEAN_IP_FETCH.md](CLEAN_IP_FETCH.md) for the
retired setup, kept for historical reference).

---

## Quick reference: pages, switches and tests (2026-12-31)

| Task | How |
|---|---|
| Change any page | Edit `index.html` (or the body in `scripts/build_hi_page.py`), then `python scripts/build_hi_page.py`, `python scripts/bump_sw_version.py <version>`, and the first command again |
| Switch a feature off | Its line in `flags.js` to `false`, then the three commands above |
| Stop reading a jeweller | [RETAILER_TAKEDOWN.md](RETAILER_TAKEDOWN.md) |
| See the Worker's windows and its last starts | Its `/status` page. Its address and the redeploy steps are in `worker-deadman/README.md` |
| See failures behind a green tick | The run's summary, or `python scripts/read_ops_log.py --days 1`: lines that start with "non-blocking" |
| Apply a look that passed | [WEEKLY_ROUTINE.md](WEEKLY_ROUTINE.md), section 8 |

---

## Dead-man's switch (last redeploy 2026-09-10, verified live same day — AB2, audit 2026-09-10)

A second, unrelated Cloudflare Worker — `gold-rate-tracker-deadman`, on the
same Cloudflare account the retired worker above ran on — independently
checks the public site's `data/forecast.json` freshness and alerts to the
existing ntfy topic at WARN / ESCALATE thresholds on `predicted_at` age. See
"Threshold ladder" above for the decided Option C values. Unlike every other
alert in this project, it does not run inside GitHub Actions, so it keeps
working if GitHub Actions' own scheduling ever stops firing. See
[worker-deadman/README.md](../worker-deadman/README.md) for the deploy
procedure.

**MASTER IS NOT THE SAME CLAIM AS DEPLOYED — this section is the record of
the last time someone actually checked, not a standing guarantee.** A code
change only reaches production on an explicit `wrangler deploy`; the gap
between master and deployed has previously run 7+ days (2026-08-28 →
2026-09-04) while every automated metric read healthy. Do not trust a
threshold number, in this doc or anywhere else, that says "master carries
X" as a claim about what's live — re-verify with the commands below.

**How to check current deployed state (AB2, verified working 2026-09-10):**

```bash
cd worker-deadman
wrangler deployments list          # timestamps of every past deploy
wrangler versions view <version-id> --json   # bindings + a content etag
                                              # for the currently active version
```

Cloudflare's `GET .../workers/scripts/{name}/content` API rejects an
OAuth-login token with error 10405 ("method not allowed for this auth
scheme") — confirmed 2026-09-10, needs a legacy API-key credential GG would
have to provision separately, not available from a `wrangler login` session.
`wrangler init --from-dash <name>` also does **not** reliably work around
this: on this session it printed "SUCCESS" and crashed immediately after
(`Assertion failed: !(handle->flags & UV_HANDLE_CLOSING)`, a Windows-specific
wrangler/npm crash) and silently fell back to writing the generic
create-cloudflare placeholder template — inspect the downloaded `src/`
file's actual content before trusting it came from the dashboard, the
"SUCCESS" message alone is not evidence. The reliable fallback: run
`wrangler deploy --dry-run --outdir <dir>` against the local checkout and
compare its printed `Total Upload: X KiB / gzip: Y KiB` line against the
real deploy's own logged upload size (`~/.wrangler`'s (or, on this machine,
`%APPDATA%\xdg.config\.wrangler`'s) `logs/wrangler-<timestamp>.log` for the
deploy in question) — a byte-size match is corroborating, not conclusive
(two different threshold values of the same digit-length produce identical
bundle size), so also read the constants directly out of the dry-run
`index.js` bundle (`grep -n "_THRESHOLD_HOURS\|_WARN_HOURS\|_ESCALATE_HOURS"
index.js`) as the actual check.

**Also note:** `wrangler kv key get`/`key list` default to **local**
simulated storage, not the production namespace, unless you pass `--remote`
explicitly — this cost a full round of this session's own verification (an
apparently-empty KV namespace that was actually just the local default,
confirmed the values were present once `--remote` was added). Always pass
`--remote` when reading production KV state from the CLI.

**Verified live 2026-09-10** (this session, AB2): `wrangler deployments
list` shows the most recent deploy at `2026-09-10T08:41:36Z` (version
`be46ae65...`), run from this machine's own `worker-deadman/` checkout.
Hitting the Worker's public manual-trigger endpoint
(`https://gold-rate-tracker-deadman.gg5678g.workers.dev/`) twice returned a
correctly-computed live classification both times
(`{"level":"ok","ageHours":4.45,...}`, matching `data/forecast.json`'s real
age independently re-fetched at the same moment). Production KV (`--remote`)
holds all three expected keys: `deadman:last_state`
(`{"level":"ok","lastSentAtMs":...2026-09-05T11:00Z}`),
`deadman:tanishq_last_state` (`{"level":"ok","lastSentAtMs":...2026-09-08T11:30Z}`),
and `deadman:last_heartbeat_date_ist` = `2026-09-10` — the heartbeat fired
today, from the cron (not from this session's manual triggers, which both
reported `heartbeatSent: false`, i.e. already sent earlier that day).
**Not yet verified:** the heartbeat repeating across an IST day rollover
(one write only proves the redeploy took, not that it recurs) — re-check
`deadman:last_heartbeat_date_ist` after the next IST midnight (~18:30 UTC)
advances past `2026-09-10`. **Not yet verified:** exact byte-for-byte
confirmation that the deployed threshold constants equal master's
`WARN=10h`/`ESCALATE=16h` etc. — the dry-run bundle size (14.82 KiB / gzip
4.05 KiB) matched the real deploy log's logged upload size exactly, and
every other behavioral signal above is consistent with the deploy being
sourced from this exact working tree, but that is strong circumstantial
evidence, not a content hash match (the API path for a hash match is
blocked per above).

---

## Bug #4 — bot-sync PRs don't auto-merge (FIXED 2026-07-17, PR #183)

**Status: fixed. `lint.yml` now forwards its real result as a Commit Status
(`post-required-check-status` job) in addition to the normal Check Run, sidestepping the
PR-linkage question entirely — Commit Statuses are SHA-scoped and branch protection
matches required contexts by name across both APIs. Proven 3/3 on live `check-price.yml`
cycles (00:15, 00:21, 00:26 UTC 2026-07-17): every merge succeeded on bot-pr-sync's FIRST
attempt, ~3 seconds after checks went green, zero `"policy prohibits"` rejections. `#169`'s
ntfy alert is untouched and remains the permanent backstop regardless.**

The section below is kept as the full diagnostic timeline — three different theories were
tried before landing on the actual fix, and the history is worth more than a clean summary
would be if this ever regresses. Read it before assuming a new bypass mechanism is needed;
the working fix (Commit Status forwarding) is a completely different lever from either of
the two abandoned bypass attempts.

Every `bot-pr-sync` merge (`bot/data-sync`, `bot/og-image`, `bot/direction-eval-sync`,
`bot/ibja-backfill-sync`, `bot/backtest-sync`) had been failing with `"Pull request #N is
not mergeable: the base branch policy prohibits the merge"` on effectively every cycle for
weeks, even with both required checks (`lint`, `pwa-js`) `success` on the head SHA.
`#169`'s ntfy alert exists specifically to catch this; the owner had been manually
clicking merge on each stuck PR since PR #160 first (unsuccessfully) tried to fix it.

**First-pass root-cause theory (since disproven as stated):** classic branch protection
was blocking scoped tokens (PAT, App installation token) even with `enforce_admins:
false`, because check-runs dispatched via explicit `workflow_dispatch` (not a native
`pull_request` event) weren't linking to the PR for merge-eligibility purposes. Two bypass
mechanisms were tried against this theory and both failed identically:

1. **User PAT (`CI_MERGE_PAT`, fine-grained, PR #160).**
2. **GitHub App with a Ruleset `bypass_actor`** (created, tested, then fully reverted same
   session — ruleset deleted, App deleted, secrets removed, all 5 workflows confirmed
   byte-identical to pre-experiment). Ruleset `bypass_actors` only exempt an actor from
   that ruleset's *own* rules, never from a separately-configured classic protection rule
   — irrelevant here since classic protection was the actual blocker either way.

**Re-diagnosis, same session, after both bypasses failed:** re-reading `lint.yml`'s
trigger verbatim showed `pull_request: branches: [main, master]` with **no `paths:`
filter at all** — nothing should exclude bot PRs from the native trigger. Checking actual
run history (not `gh pr checks`, which was reporting stale/empty results) confirmed a
native **`pull_request`-triggered** check-suite genuinely fires on `CI_MERGE_PAT`-authored
pushes, alongside the redundant `workflow_dispatch` one bot-pr-sync explicitly requests.
Once that native check-suite existed, `gh pr checks` correctly linked the checks and
`gh pr view` reported `mergeable: MERGEABLE, mergeStateStatus: CLEAN` — durable across
repeated checks, including after master advanced further. **This directly contradicts an
earlier SHA from the same session** (~17:38 UTC, during the App-token test's rapid
successive force-pushes) which shows *only* a `workflow_dispatch` run, no paired
`pull_request` one.

**What this means:** the checks-not-linking theory, as originally stated ("workflow_dispatch
checks structurally can't satisfy required_status_checks"), is **wrong** — native
`pull_request` checks clearly can and do satisfy it. What's genuinely uncertain is *why*
the native trigger doesn't always fire reliably. Leading unconfirmed hypothesis: GitHub's
`pull_request` synchronize-webhook delivery may be unreliable under rapid repeated
force-pushes to the same branch — exactly what bot-pr-sync's own resync loop and this
session's intensive testing were doing. Not confirmed; `gh api`'s raw REST endpoint was
intermittently returning malformed responses during the investigation, blocking one
follow-up check (`required_status_checks.strict`) that would have ruled out a "branch
behind" explanation cleanly.

**A short observation window followed** (natural scheduled cycles, no code changes) to
distinguish "webhook flakiness, needs a different mitigation" from "reliably broken in
steady state." Superseded before completing — GG requested the deterministic fix directly
rather than continuing to measure trigger reliability. In hindsight the webhook-flakiness
question was a red herring for the actual FIX (though it may still explain the original
*symptom*): the real lever was never "make `pull_request` fire reliably," it was "give
branch protection a satisfying status through a channel that doesn't depend on `pull_request`
firing at all."

**The actual fix (PR #183, 2026-07-17):** added `post-required-check-status` to
`lint.yml` — `needs: [lint, pwa-js]`, gated on their real result (`if:
needs.lint.result == 'success' && needs['pwa-js'].result == 'success'`, never posts on
failure), running with `GITHUB_TOKEN` under job-level `permissions: statuses: write` (repo
default is read-only; `CI_MERGE_PAT`'s scope untouched). Posts two Commit Statuses
(`POST /repos/{owner}/{repo}/statuses/{sha}`, `context: "lint"` / `"pwa-js"` — exact
required-context names, confirmed via `gh api .../branches/master/protection`) to
`github.event.pull_request.head.sha` (pull_request-triggered runs) or `github.sha`
(workflow_dispatch/push). Branch protection's `required_status_checks.contexts` matches by
name across *both* Check Runs and Commit Statuses — a Commit Status has no check-suite or
PR-linkage concept to fail, regardless of which event triggered the workflow. No branch
protection setting was touched (`required_status_checks: [lint, pwa-js]`, `strict: true`
unchanged); `strict: true` needed no separate handling since `bot-pr-sync` already
rebases-before-push and resyncs on `BEHIND` (redispatching `lint.yml`, which re-posts fresh
statuses against the new SHA automatically).

**Proof:** 3 consecutive manual `check-price.yml` dispatches, each merging its
`bot/data-sync` PR (#184, #185, #186) on bot-pr-sync's first merge attempt:

| Cycle | PR | Checks-green → merge attempt | Result |
|---|---|---|---|
| 1 | #184 | 00:15:34 → 00:15:37 UTC (3s) | Merged, no rejection |
| 2 | #185 | 00:21:17 → 00:21:20 UTC (3s) | Merged, no rejection |
| 3 | #186 | 00:26:51 → 00:26:54 UTC (3s) | Merged, no rejection |

Compare to the pre-fix pattern: every historical cycle retried the merge call every ~12s
for the full 15-minute window and failed every single time with `"the base branch policy
prohibits the merge"`.

---

## Custom domain (deferred)

No domain has been purchased. Steps to add one when ready:

1. **Buy the domain on Cloudflare** (~₹800/yr for a `.in` domain; this is the only paid component of the whole stack). Cloudflare is preferred over other registrars because DNS propagation is fast and the management UI is clean.

2. **Add a CNAME record in Cloudflare DNS:**
   - Type: `CNAME`
   - Name: `@` (or `www`, depending on preference)
   - Target: `gaurav-gandhi-2411.github.io`
   - Proxy status: **DNS only** (grey cloud) — GitHub Pages requires direct CNAME, not Cloudflare proxy

3. **Add a `CNAME` file to the repo root** containing only the bare domain, e.g.:
   ```
   goldrate.in
   ```
   Commit and push. GitHub Pages reads this file to configure the custom domain.

4. **Enable HTTPS in GitHub Pages settings:**
   - Settings → Pages → Custom domain → enter domain → Save
   - Wait ~10 minutes for DNS propagation
   - Tick **Enforce HTTPS** — GitHub provisions a free Let's Encrypt certificate automatically

5. **Update the OG image URL** in `index.html` from the GitHub Pages URL to the custom domain once it's live:
   ```html
   <meta property="og:image" content="https://goldrate.in/og.png" />
   ```

Nothing to configure in this repo until the domain is purchased.

---

## What runs on a data-only PR (GG decision 2026-10-30, option C; live from the switch PR)

On 2026-10-29 an unpinned pandas-stubs release turned mypy red on master's code, and because the
required `lint` job ran every code check on bot data PRs too, no data reached the site for ~19.5 h.
A PR that changes only data cannot break the code, so the `lint` job now decides such a PR by the
data and by the proof that the lock installs, not by the code linters.

Which PRs: the job's `Scope` step (id `scope`) computes `data_only` from MASTER's
`scripts/ci_scope.py` and master's bot-pr-sync allowlist, never the PR's own copies. Only an explicit
`true` is data-only. A missing, failed, timed-out or false output reads as FULL: every step runs.

| | Steps of the `lint` job |
|---|---|
| Always (both paths) | checkout, setup-python 3.11 and 3.12, Scope, `Install ML dependencies` (the pinned lock), `Show installed versions`, `Installed versions equal the lock`, `Check raw data stays encrypted (ADR 060)`, the decision record |
| Always on a PR / dispatched branch, **report-only** | `PR hygiene: secret scan + large files` (`scripts/pr_hygiene.py`; runs on data-only and full PRs, not on push or schedule) |
| Data-only PR only | `scripts/validate_data.py` (fails the job unless it passes), then the tests that read `data/` (**blocking** since 2026-11-14, see below) |
| Skipped on a data-only PR | `pip install pre-commit`, `pre-commit run --all-files`, smoke tests, the full pytest suite, JS test registry, hollow-run (test count) guard, plain-language, retailer-language, computed-claims, metrics provenance |

`tests/test_lint_data_only_switch.py` holds this table, evaluates every step's `if:`, and fails if a
step is added to the job without being classified (so a new check cannot be silently skipped on data PRs).
The other required contexts (`pwa-js`, `scraper-dependency-guard`) and every other job are unchanged.

The data-reading tests are selected at run time by `scripts/select_data_tests.py --measured
tests/data_reading_tests.txt`: the static scan of `tests/` (a test file whose source names `data/`, a
`DATA_DIR`-style constant, or a module constant that points into `data/`) UNION the committed list of
files measured reading `data/` by `scripts/data_reads_plugin.py` (a listed file that no longer exists is
dropped). If no selection can be computed (script error, unreadable or empty result) the step runs the
FULL suite instead, never nothing. Known blind spots, stated: a NEW test file that reads `data/` only
through a module's default path is in neither list until the measurement is refreshed (the static scan
alone missed 6 of the 31 reading files in the 2026-11-03 measurement); a test that reads `data/`
through a child process is seen only by the static scan. **The data-reading test step has been
BLOCKING since 2026-11-14 (GG decision 2b).** It ran report-only first (standing rule, 2026-10-30):
101 clean data-only runs between 2026-11-07 and 2026-11-13 (`data_tests=success` in each decision
line, 2 other data-only runs failed at `validate_data.py`, correctly: one was a probe, one a real
Rs.0 forecast), 0 false positives; the clock guard found no selected test that depends on the hour or
date. A failing selected test now fails the lint job (and so blocks the data sync); the decision record
still prints a `::warning title=data-only-tests::`. Fix the test or the data, never the selection.
`test_the_data_test_step_is_blocking` pins it. Refresh the measurement:
`DATA_READS_OUT=/tmp/r.json pytest -m "not integration" tests/`, then list the test files whose
`data_reads` is non-empty (or that appear in `collect_reads`) in `tests/data_reading_tests.txt`.

**Secret scan and the 10 MB check (GG 2c, 2026-11-13).** A data-only PR skips `pre-commit run --all-files`, which stopped two hooks running on it: gitleaks and `check-added-large-files` (`--maxkb=10240`). A finding while fixing that: the pre-commit gitleaks hook's entry is `gitleaks git --pre-commit --redact --staged --verbose`, and a CI checkout has nothing staged, so even on full PRs that hook scanned nothing in CI. The `PR hygiene` step now runs `scripts/pr_hygiene.py` on both kinds of PR (and on a dispatched branch): the pinned gitleaks v8.30.1 (SHA-256 of the tarball committed in `scripts/pr_hygiene_gitleaks.sha256`, verified before the binary runs) over the PR's own commits (`refs/ci-scope/master..<head>`), and a size check of every added, modified or renamed file in the Scope step's change list. It prints one line, `PR-HYGIENE: secret_scan=<ok|FOUND n|could-not-verify|skipped> large_files=<ok|n over limit|could-not-verify> mode=report`; a failed download, checksum, timeout or unreadable change list reads could-not-verify, never ok, and a `::warning title=pr-hygiene::` is printed for anything not ok. **It is REPORT-ONLY (`continue-on-error: true`, `MODE = 'report'`) until 5 clean real runs spanning at least 24 hours**, each with the line read (a skipped or could-not-verify run does not count); the flip is a separate PR that cites the run IDs and edits `tests/test_pr_hygiene.py` and `tests/test_lint_data_only_switch.py` deliberately. Limits: only commits in the range are scanned, so history before the PR is not re-scanned; the step runs the PR's own copy of the script (unlike Scope, which uses master's), which matters when it becomes blocking; the check-added-large-files hook still runs on full PRs through pre-commit as well. Bump gitleaks by changing the version, the checksum file and the pre-commit `rev` together (`tests/test_pr_hygiene.py` checks they agree).

Every run prints one line, `DATA-ONLY DECISION: scope=... validate=... data_tests=... result=...`
(the old `DATA-ONLY SHADOW:` line, which compared against a full run, no longer exists: a data-only run
no longer has a full run to compare with).

Rollback: revert the switch PR. That restores the shadow step and runs every code check on every PR.

## Clock guard (blocking since 2026-11-15; added 2026-11-14)

Why: on 2026-11-06 `lint` was red about 9 h because a test called `ml.notifications.main()`, which reads the
real clock, and inside the T8 digest windows (08:00-13:59 and 18:00-21:59 IST) `main()` really sends a digest.
`tests/clock_guard.py` records every test that reaches a real `datetime.now()` / `utcnow()` / `today()` /
`date.today()` in an `ml.*` or `scripts.*` module without pinning it.

- **Mode**: `MODE = "fail"` in `tests/clock_guard.py` since 2026-11-15 (it was report-only before). A new
  unreviewed unpinned read makes the pytest session exit 1 (`pytest_sessionfinish` in `tests/conftest.py`). The
  output ends with a "clock guard (fail)" table (module, number of tests, example) and, under GitHub Actions,
  one `::warning title=clock-guard::` line. `tests/test_clock_guard.py` pins `MODE == "fail"`.
- **Reading the report**: an empty section means every unpinned read is on the allowlist. A row is a NEW,
  unreviewed read. Ask: can the test outcome differ by hour, weekday or date? Yes: pin it. No: add
  `tests/test_file.py ml.module  # one-line reason` to `tests/clock_guard_allowlist.txt`.
- **Pinning a test**: `monkeypatch.setattr(module, "datetime", FixedDatetime)` (a `datetime` subclass whose
  `now` returns a fixed aware instant), or patch the module's `_now()` helper, or pass `now=` when the function
  takes it. Any of these keeps the guard class from being reached, so nothing is recorded.
- **Finding window-dependent tests**: `python scripts/clock_sweep.py <test files>` runs them at fixed instants
  (weekday and Sunday, both T8 windows, month-end, year-end) and lists tests whose outcome differs.
- **Limits**: it cannot see `time.time()`, subprocess clocks, clock reads inside test files or third-party code.
- **Flip rule** (`.claude/CLAUDE.md`, new checks start non-blocking): `MODE` becomes `"fail"` only in a separate
  PR that cites 5 clean real runs spanning at least 24 h, each with the report read. The flip also needs the
  `pytest_terminal_summary` hook in `tests/conftest.py` to turn `should_fail` into a failed session.

## Known constraints

- ~~MLflow runs locally only (port 5001). CI inference is CPU-only via ONNX; no tracking in CI.~~ **Retired (ADR 009).** MLflow and ONNX runtime removed with the neural models.
- ~~Training requires CUDA 12.4; RTX 3070 Laptop has 8 GB VRAM — sufficient for TFT (hidden=32) and N-BEATS (128 wide).~~ **Retired (ADR 009).** Local GPU training retired; TFT and N-BEATS removed.
- ~~GitHub Actions inference venv has no PyTorch or MLflow — only `onnxruntime` for neural model inference.~~ **Retired (ADR 009).** Neural model inference path removed; CI runs Chronos-Bolt-Tiny (zero-shot) or naive flat-hold.
- ~~Gold prices exhibit near-random-walk behaviour; the model may not beat the naive baseline on MAE. Documented in `models/production/*-meta.json`.~~ **Retired (ADR 009/012).** No trained model competes against naive; the production forecast IS naive flat-hold. Near-random-walk behaviour is still true and documented in the README.
- ~~`models/local/` is gitignored — PyTorch `.pt` checkpoints and Optuna DBs stay on your machine.~~ **Retired (ADR 009).** No local training artifacts; `models/local/` no longer used.
- WANDB is **not wired** in this project. The `.env` file previously contained `WANDB_API_KEY`, `WANDB_ENTITY`, and `WANDB_PROJECT` stubs which have been removed (Phase 1 audit confirmed no `wandb` imports anywhere in the codebase). Do not re-add these without a tracking ADR.

---

## Frontend PR device-check (required)

**Trigger:** any PR that touches `app.js`, `index.html`, `style.css`, or `service-worker.js`.

After the PR merges and the live site updates (Pages rebuilds within ~1 min of the master push):

1. Open the live site on a real iOS device (Safari).
2. Force a fresh service worker: open App Switcher (swipe up, hold), swipe the app away, reopen from Home Screen. This evicts the cached shell and forces the new SW to install. See also the "iOS standalone PWA" note in CURRENT_STATE.md for full SW lifecycle context.
3. Verify the specific UI change from the PR on the live site — not just "no blank screen."
4. If a regression is found, open a follow-on fix PR immediately (do not revert unless blocking).

**Background (Φ13, 2026-06-03):** WI-5 (info-panel) and Φ9B-3 (two-click nav) were both verified code-review-only and discovered post-merge on device. The root cause was this check being skipped, not a missing preview URL. A PR preview deploy was evaluated and rejected — the viable no-dependency option (GH Pages subpath) would add a new production failure mode to `check-price.yml`; third-party options (Netlify/Cloudflare) break the Rs.0/no-external-dependency discipline. See PROGRESS.md Decision Log §Φ13.

---

## Honesty-ADR audit: user-facing copy paths (required)

**Trigger:** any PR that implements or updates an ADR that changes what the system can *claim* — accuracy framing, probability language, direction-signal scope, forecast vs. description framing, buy-timing advice.

**Why this exists:** 7 copy-path misses to date. 3 of them were pure copy-layer misses — the fix landed in one consumer, and a sibling consumer generating independent copy was not in scope. The fix scope has been the primary consumer; the pattern is the sibling. Structural guard: when an honesty ADR lands, iterate this list before closing the PR.

**Complete list of user-facing copy-generating paths:**

| # | File | Function / constant | What copy it generates | Last audited |
|---|------|---------------------|------------------------|--------------|
| 1 | `ml/notifications.py` | `_build_t8_content()` | T8 morning/evening digest directional hint: "Prices may edge up/ease a little." | PR #84 (Φ9A gap) |
| 2 | `ml/notifications.py` | `_check_t1()` … `_check_t7()` bodies | T1–T7 notification titles and bodies; T7 lean_hint strings | Φ9A |
| 3 | *(retired 2026-08-10)* | — | `ml/commentary.py` removed — the Groq-generated blurb it wrote had no remaining consumer once "Today's read" moved to a deterministic client-side synthesis (`composeTodaysRead()` in `app.js`, undocumented in this table as of this edit — see CHANGELOG.md). | Φ18B (2026-06-05) → retired |
| 4 | `app.js` | `computeVerdict()` | Verdict card headline + reason: "Trending down/up this week" / "Roughly flat this week" + reason template | Φ9A (INV-2) |
| 5 | `app.js` | `computeGoodPriceSignals()` | Good-price verdict lead (4-tier: "Today's price is low for the past month" / "on the lower side" / "around usual levels" / "on the higher side this month"), proof line ("Cheaper than X% / More expensive than X% of the N days in the past month"), data-sufficiency degrade note (when <30 days), supporting lines, divergence note | Φ18A (2026-06-05) |
| 6 | `app.js` | `renderModelSignal()` vol-context block | 4 regime-conditional strings: "Gold has been more/calmer volatile than usual lately — about ±₹X over 5 days." / "Gold has been moving about ±₹X over 5 days lately." / "Gold's price typically moves about ±₹X over 5 days." | Φ10B |
| 7 | `app.js` | `renderModelSignal()` methodology accordion | "How accurate is this forecast?" panel: flat-hold framing, 56%/63% vs ~70% base rate, no-directional-edge claim; PI range framing ("Covers typical 5-day moves X% of the time"); direction-signal note ("Current price-move alerts use 7-day momentum — not the AI direction model") | Φ8C' |
| 8 | `app.js` | `renderDriverContext()` | Attribution headline (7d, only when attribution_valid=True): "Gold is up/down ~Rs.{total} over the past week — about Rs.{x} from a weaker/stronger rupee and Rs.{y} from global gold prices." Driver-state (30d, 3-branch): B1 (driver >2%): mechanism sentences; B2 (premium-dominated, both drivers <2%): "Indian gold has moved more than global prices or the rupee explain this month — local factors such as import costs or seasonal demand are driving the difference."; B3 (all flat): "Gold has been stable this month; no major driver moved much." — PAST-TENSE ONLY, no forecast, no buy/sell. | Φ14-2 (2026-06-03) |
| 9 | `index.html` | Static section headings, `<summary>` accordion text, `aria-label` attributes | Section `<h2>` labels ("How past estimates have held up"), track-record section aria-label, methodology accordion summary ("How this works · how good is this? · historical checks"), canvas aria-labels, comparison card labels ("30-day floor") | Φ18C (2026-06-05) |
| 10 | `app.js` | Hardcoded strings inside `renderMethodology()` template literals and `renderComparisons()` `textContent` assignments | Methodology card heading/stat strings ("5-day range", "Assume no change", "How accurate is this?", "Estimate accuracy — last 7 days"); Chart.js dataset label ("Flat-hold estimate"); verdict-rule body ("estimate or 30-day average"); floor card sub-text ("above this month's lowest"); dynamic accuracy clause in direction-signal meth-note (bt.dir_acc_5d_chronos) | Φ18C (2026-06-05) |
| 11 | `app.js` | `refreshData()` catch block; `init()` load-error catch block | State-honesty error copy: "Couldn't refresh — showing last update from {rel_time}" (refresh fail, `#stale-banner`); "Price unavailable" (hero on load fail); "Couldn't load the latest price. Check your connection and try again." (commentary on load fail) | Φ16 (2026-06-03) |
| 12 | `app.js` | `updateOfflineBanner()` | Offline copy: "Offline · showing last loaded data from {rel_time}" and "Offline · no data loaded yet" — shown in `#offline-banner` when `navigator.onLine === false` | Φ16 (2026-06-03) |

**Grep to find all paths before closing a honesty PR:**

```bash
# Generated-copy paths (Python):
grep -rn "SYSTEM_PROMPT\|lean_hint\|_build_t8_content\|body +=" ml/
# Generated-copy paths (JS functions):
grep -n "computeVerdict\|computeGoodPriceSignals\|volNote\|renderDriverContext\|renderMethodology\|renderComparisons" app.js
# Static HTML labels and aria — these were the §11 blind spot (Φ15):
grep -in "forecast\|predict\|expected" index.html
# Hardcoded strings inside template literals — also missed pre-Φ15:
grep -n "meth-heading\|meth-stat-value\|cmp-label\|dataset\.label\|textContent\s*=" app.js | grep -v "^\s*//"
```

**Instruction:** When an honesty decision (ADR) changes what we can claim, audit every row in this table before marking the PR ready. These generate user-facing copy and are easy to miss in a fix's scope — 8 misses to date. Update the "Last audited" column when you confirm a path is still compliant.

**§11 blind-spot note (Φ15):** Rows 9 and 10 were added because the original §11 only listed JS *functions* generating copy — it missed static HTML labels (`<h2>`, `aria-label`, `<summary>`) and hardcoded strings inside template literals in render functions. The `grep -in "forecast\|predict\|expected" index.html` pattern is the structural guard that catches future label regressions.
