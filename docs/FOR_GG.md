# For GG: things only your account or decision can clear

## DECISIONS for GG, before the P4 look (~2027-01-13): one test or two after the morning rate, and the window P4 cannot be tested in

**What the frozen rule allows** (ADR 082, Interpretation 2, hash `1aa9c560...`). P4 is always a forecast made in a window; "morning" below means **made after the morning rate, about the same day's afternoon rate**.

| Forecast made | About | P4 against | Can it be promoted? | Wired? |
|---|---|---|---|---|
| After the US close | the next afternoon rate | P3 | yes | yes, off |
| After the morning rate | the same day's afternoon rate | hourly model, beta 0.5 | yes | yes, off |
| After the afternoon rate | the next morning rate | hourly model, beta 0.5 | **no** | no |
| After the US close | the next morning rate | nothing: P3 forecasts the afternoon rate there | **no** | no |

The frozen words for the two "no" rows (`p4_not_testable`, marked "CC's reading"): "AM-target entries are never in a window whose live model forecasts the AM fix (all AM issue slots are at or after 22:15Z, inside after_us_close, where P3 forecasts the next PM fix), and no ADR 082 issue slot falls in after_afternoon_rate (from the PM fix to 22:15Z). So P4 is tested in two windows, after_us_close and after_morning_rate, and cannot be promoted in after_afternoon_rate on this registration."

Your rule of 2026-12-20 names both daytime windows. The shadow has never logged a P4 forecast between the afternoon rate and the US close, so there is nothing to score for the second one.

**Decision 1. Two registered tests cover P4 after the morning rate.** ADR 087 (#4907, 2026-12-20 early) judges it by rule v7, which may look every day from day 20 to day 180. Interpretation 2, decided by you later that day, judges the same window once and calls a failing look final. If both stand, P4 could fail on ~01-13 and still be promoted later by ADR 087.
- (a) Interpretation 2 alone decides. ADR 087 is closed unread, before any look. **CC's recommendation:** it is your later and more specific decision, and one test keeps the error rate you chose. ADR 087 has no look tool, so nothing is lost.
- (b) Both stand, and the total error rate for this window is higher than 5%.

**Decision 2. P4 after the afternoon rate.**
- (a) Register a new forward test: new issue times between 11:30 and 22:15 UTC for the next morning rate, against the hourly model, the same statistics, at least 20 forward days from its own start. It needs its own frozen rule and writer. It does not touch ADR 082.
- (b) Leave the hourly model there and decide after the January look. **CC's recommendation:** if P4 fails its first look, the second test is not worth building; if it passes, start (a) then.

Until you answer, neither ADR changes and nothing extra is built. Reply e.g. "P4: 1a 2b".

## DECISION for GG, any time: send IBJA the permission request below, or not

CC has sent nothing and will not. Read it, change what you like, and send it from your own address.

- **To:** `info@ibja.in`
- **Cc:** `nagaraj.iyer@ibja.in`
- **Where the addresses are from (read 2026-12-27):** both are on IBJA's contact page, https://ibja.co/Contact.aspx. IBJA's Terms and Conditions there give `info@ibja.in` for questions about the terms. IBJA names `nagaraj.iyer@ibja.in` for its rates and API, there and on its API site, https://www.indiagoldratesapi.com/.
- **You can send it now.** The silver rate it describes went live on 28 December 2026 (#5213). Point 4 also describes the silver chart: send it once /silver/ is live.

> **Subject:** Request for written permission to show IBJA gold and silver rates on a free website
>
> Dear IBJA team,
>
> My name is Gaurav Gandhi. I am an individual developer, and I run a free website that helps people in India understand the gold price before they buy jewellery:
>
> https://gaurav-gandhi-2411.github.io/gold-rate-tracker/
>
> The site is not a business. It is free, has no ads and no sign-up, and sells nothing.
>
> It uses the rates you publish on ibjarates.com. This is what it shows:
>
> 1. Gold: an estimated shop price per gram for 22K, 24K and 18K. It is worked out from your afternoon rate and adjusted to the level of shop prices. The page calls it an estimate and does not show your own rate figure. When Tanishq's listed price is available, the top of the page shows that price instead.
> 2. Gold history: a chart and a table of the same estimates, daily from 1 June 2026, and one point a month for most earlier months back to January 2022.
> 3. Gold, next rate: a range for your next rate, at the level of shop prices, and a chart comparing past estimates with the rate that followed.
> 4. Silver, on its own page: your latest silver 999 rate without GST, per kg, per 10 g and per gram, with its date and its change since the previous day, and a chart of your afternoon silver rates since 28 August 2026, one rate per publishing day. The numbers behind the chart are in a public file on the website. So your silver rate history is published now, without your permission so far. If you want it taken down, I will do so as soon as you tell me.
>
> Because the adjustment is a simple one, your gold rate could be worked out from the estimates.
>
> The site's program reads your public rates page about 8 to 12 times a day, twice each time. The page is updated when you publish a new rate.
>
> The foot of the page names IBJA as the source, with a link to ibjarates.com. I will gladly use any other wording or link you prefer.
>
> May I have your written permission:
>
> (a) to keep showing the above, and
> (b) to show a chart of your past gold rates too, with IBJA named as the source?
>
> If you allow this on certain conditions, please tell me what they are. If you would like anything changed or removed, tell me and I will do it promptly.
>
> Thank you for your time.
>
> Gaurav Gandhi
> [the email address or phone number you want them to reply to]

**How each statement was checked (2026-12-27):**

| Statement | Check |
|---|---|
| Free, no ads, no sign-up | The live page has none; README says the same. "Sells nothing" and "not a business" are yours to confirm |
| Shop-price estimate for 22K, 24K, 18K; IBJA's own figure not shown | Read the live page with every section open, and every line of How we know that names a rate, IBJA or a source. On 27 December the top price was Tanishq's listed rate |
| Daily from 1 June 2026, monthly back to January 2022 | `data/ibja_derived_prices.json`: 142 days, first 1 June, last 24 December. `data/long_history_monthly.json`: 41 of the 53 months from January 2022 to May 2026 |
| A range for the next rate, and a chart of past estimates | On the live page |
| Silver page: rate, change, chart since 28 August 2026, public file | `data/silver_history.json`: 80 days, first 28 August, last 28 December; `silver.js` draws it (2026-12-29) |
| 8 to 12 reads a day | Price runs on 21, 22, 23, 24 and 26 December: 12, 8, 8, 8, 12. Each reads the page once for gold, and once more for silver after #5213. A failed read is tried again |
| Source named and linked at the foot of the page | On the live page |

**One thing the letter leaves out, for you to decide:** IBJA's own gold rates are encrypted in the repository since 9 October 2026, but older copies are still in its public git history (ADR 060). If you want to tell IBJA, add: "The site's code is public. Older versions of it, from before 9 October 2026, still contain a file of your gold rates." CC's suggestion is to add it, because they can find it themselves.

## OPTIONAL, weekly, 2 minutes: Google Search Console

CC cannot read its data without your Google login. New properties usually show little for the first days.

1. Open https://search.google.com/search-console and choose the property `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/`.
2. **Performance > Search results**, last 28 days. On the **Queries** tab, note the five queries with the most impressions, and any with many impressions but almost no clicks.
3. The **Pages** tab: is `/hi/` listed, and does it get impressions?
4. **Indexing > Pages**: are the main page and `/hi/` indexed? If not, note the reason it gives.
5. Paste what you noted into a CC session if you want titles or text changed because of it.

## DONE 2026-12-27: GG merged #5144 and answered "30-day: a" (alert only). Only the anytime-valid monitor can demote a band; the 30-day check writes one plain line in the daily summary. Recorded in ADR 082 as Interpretation 4 (#5165, merged).

## DONE 2026-12-26: GG answered "A2c" (a ok, range only until P4 passes; b ok; c changed to an anytime-valid monitor from 10 live days; d ok). Recorded in ADR 082 as Interpretation 3 (#5144). Search Console verified and sitemap submitted by GG; #4954 (/hi/) merged by GG.

## DONE 2026-12-20: GG answered "A2b" (HLN-corrected DM with n = distinct fixes; P4 per window against the live model, BH, 20 days). Recorded as ADR 082 Interpretation 2 (hash 1aa9c560...); the P4 look is in `scripts/look_adr082.py --look p4`. The CC readings it had to add are listed in the ADR; correct any before 2027-01-11.

### (record) DECISION 2026-12-20: two more points of the ADR 082 looks to fix before anyone looks (A2)

CC found both while building the look tools; nobody has scored any entry. Both are about how the frozen rule is applied, not what it says.

1. **Bands (look ~2027-01-04): the Diebold-Mariano test at 15 days.** ADR 082 requires one-sided DM p < 0.025 at the band look, which comes after 15 paired days. ADR 081's implementation of that test (`scripts/analysis_range_methods.hac_dm`) returns "no result" below 30 observations. Applied literally, no band could pass at 15 to 29 days.
   - (a) Use the frozen formula with no minimum n. The Newey-West lag is 2 at n = 15. The test is noisier at 15 days, but its size is controlled by the t distribution with n - 1 df and the HLN correction.
   - (b) Wait until 30 paired days (late January at the earliest) before the band look.
   - CC's suggestion: (a). The ADR names 15 days, so the 30 floor, which is an implementation detail of an analysis script, cannot be meant to apply. `scripts/look_adr082.py` implements (a), and a test pins that it equals `hac_dm` wherever both are defined.
2. **P4 (look ~2027-01-11): rule v7 cannot promote P4 as it stands.** Rule v7's `decide()` requires three things P4 doesn't have.
   - `coverage_ok`: the challenger's own walk-forward 80% range, which needs 20 earlier folds before the first scored day. P4 has only its forward days, so its coverage count is 0 at day 20 and `coverage_ok` is False.
   - `direction_ok`: needs `p_up`. P4 has a point forecast only.
   - `live_capable`: P4 has no live predictor in `ml/nextfix.py`.

   Options:
   - (a) Judge P4 at its look on rule v7's error test only, at the after-close slot: the confidence-sequence lower bound clears the 5% gain. Direction is taken as sign(P4 - pm0), compared with P3's, and must not be worse. Coverage is not a P4 gate, because a promoted P4 keeps the live band (P3's, or the band promoted on 01-04) re-centred. If P4 passes, a separate PR adds its live predictor, with a verifier and your decision on wording.
   - (b) Give P4 a conformal history from ADR 081's backtest after-close origins, flagged retro, so rule v7 runs unchanged. That mixes backtest errors into a forward gate.
   - (c) Treat the 01-11 look as information only, and register P4 as a full rule v7 challenger with a live predictor, starting a fresh 20-day clock.
   - CC's suggestion: (a). It is what ADR 082 wrote ("rule v7 against P3 on MAE at the after-close issue"), and coverage belongs to the band test.

Reply e.g. "A2b: 1a 2a". CC then records it as Interpretation 2 (own hash, like Interpretation 1) and finishes the P4 look tool. Nothing is scored before the look either way.

## (record; steps 1-4 done, tag live since #4949) 2026-12-20, brief item 3a: Google Search Console

The site has never been registered with Google Search Console, so nobody knows which searches show it, or whether Google has even indexed it. Checked 2026-12-20: `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/sitemap.xml` returned 404.

**What applies to this site:**
- The site is a GitHub *project* page at `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/`.
- You do not control DNS for `github.io`, so the **Domain** property type (DNS TXT record) is impossible. Use the **URL prefix** property.
- Google reads `robots.txt` only at the host root (`gaurav-gandhi-2411.github.io/robots.txt`, also 404 today). That file would belong to a separate repo named `gaurav-gandhi-2411.github.io`, so CC adds no robots.txt here. Nothing blocks crawling today, so it isn't needed. The sitemap is submitted directly in Search Console instead.
- Both verification methods below work on GitHub Pages under a URL prefix. **Use the HTML tag**: it is one line in `index.html`. The file method works too, but adds a file to the site root.

**Steps:**
1. Open https://search.google.com/search-console and sign in with the Google account you want to own the property.
2. Click **Add property**, choose **URL prefix** (the right-hand box), enter exactly `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/` (with the trailing slash), and click **Continue**.
3. Under **Other verification methods**, open **HTML tag** and copy the `content="..."` value only: the long code inside `<meta name="google-site-verification" content="...">`. Do **not** click Verify yet.
4. Paste the code to CC in a message. CC opens one PR that adds the tag to `index.html`; the PR body says exactly that. You merge it.
5. About 2 minutes after the Pages build finishes, go back to the same dialog and click **Verify**.
6. In the left menu open **Sitemaps**, enter `sitemap.xml` (the box already shows the prefix), and click **Submit**. CC adds `sitemap.xml` in a separate PR before then.
7. Optional: **URL inspection** -> paste the home URL -> **Request indexing**.

Data appears after 2 to 3 days. CC then reads the **Performance** report's queries (aggregate counts only) when you paste or export them. CC has no access to your Google account and won't ask for any.

## DONE 2026-12-20: ADR 082 band look read as GG decided (Interpretation 1, PR #4936); B4 = Web Push if the CPU test passes, else Telegram; Worker redeployed (`worker-status-3-20261220`); b0key/b0dl deleted by GG

## (record) DECISION 2026-12-20: two readings of the ADR 082 band look, to fix before anyone looks (brief A2)

The frozen ADR 082 rule defines the bands' promotion by ADR 079's criteria. ADR 079 was written for one band per day. ADR 082 has up to 4 entries per paired PM fix, and says only that "entries of one target fix are averaged within the fix". Two points are therefore open. They must be fixed in a dated amendment BEFORE the look; nobody has scored any entry, and the effect guard pins that.

1. **Coverage and the Wilson interval: per entry or per day?**
   - (a) Per entry, as ADR 081's backtest counted coverage, e.g. "R4 83.4%" over origins.
   - (b) Per day, with a day's hit taken as the share of its entries that hit. The Wilson interval then needs whole counts, so it would be the majority rule or the after-close entry only.
   - CC's suggestion: (a), so the forward test measures what the backtest measured. The per-fix averaging is kept for the Winkler Diebold-Mariano test, where it removes the within-day correlation.
2. **Width: against what?** The live P3 band is one band per day, issued after the US close (about 14 h before the PM fix). Shadow entries run 1 to 14 h before the fix, so the near-fix ones are narrower by construction.
   - (a) Compare only the after-close entry (PM slot 0) with the live band, like for like. This is the same slot P4 is judged at.
   - (b) Compare the mean over all entries with the live band. That flatters the bands.
   - CC's suggestion: (a) for width and Winkler, and (a) of question 1 for coverage. Reply "A2: 1a 2a", or your own reading. CC then writes the amendment (rule hash unchanged; a dated note) and the look tooling as a DRAFT. The tooling needs the effect guard's allow-list changed, which is your decision.

## (record) DONE 2026-12-20 by GG: delete two scratch folders CC was not allowed to delete

Auto mode denied CC's `rm -rf` of the B0 one-time key and the decrypted visitor file. They are in CC's session scratchpad: `C:\Users\gaura\AppData\Local\Temp\claude\f85a3b0e4966fc74\a3f06dc3-3fad-4c75-8612-80c994ed4cd9\scratchpad\b0key` (the private key) and `...\scratchpad\b0dl` (ciphertext, unwrapped key, decrypted weekly totals). The artifact on GitHub expires on its own after 1 day.

## DECISION 2026-12-20: price alerts (brief B4), Web Push or Telegram

Design only; nothing is built, and CC created no account, key or secret. The full comparison is in `docs/design/PRICE_ALERTS.md`.

- **A, Web Push** (recommended if a CPU test passes): stores no personal data, needs no account for visitors, and the alert text is end-to-end encrypted. On iPhone it works only after "Add to Home Screen". It needs a VAPID key pair (you generate it locally) and a new KV namespace.
- **B, Telegram bot**: simpler and works on every phone. But it stores each subscriber's Telegram chat id, and Telegram sees every alert. It needs a new bot token and a webhook secret.

Both cost $0 on the free plans. The exact steps for each are in the design doc. Reply with A or B (or "neither"); CC then builds behind a flag that stays OFF.

## (record) DONE 2026-12-20, redeployed by GG (#4922 merged as 27530982): two weekday Worker windows for the ADR 082 slots

Your decision (2026-12-20): Worker, not cron. The Worker now also opens two weekday-only windows, `shadow_am_0530` (05:30-06:30 UTC) and `shadow_pm_0830` (08:30-09:30 UTC), so ADR 082's 05:30Z and 08:30Z slots are logged without GitHub's cron or the laptop. No frozen rule changed; the same 30-minute tick and dedup are used, so there is no new Cron Trigger and nothing to pay. It takes effect only after a redeploy:

```
cd C:\Users\gaura\ml-projects\gold-rate-tracker; git switch master; git pull --ff-only; npx wrangler deploy --config worker-deadman/wrangler.toml
```

Then open the Worker's `/status` URL and paste the JSON to CC. It should show `buildId` `worker-status-3-20261220` and six windows, the last two with `"days": "Mon-Fri"`.

## DONE (merged; state VERIFIED 2026-12-20): Dependabot #4474 (cryptography 50.0.2 -> 51.0.1)

All 14 checks are green on head `b2a82b94`, and `scripts/check_required_checks_positive.py --pr 4474` passes. The merge gate refuses it for two reasons, both by design:

- Gate 3b: a major version bump has no Dependabot exemption.
- Gate 4: it touches `.github/workflows/encrypt-raw-data-migration.yml`.

What is on the branch:
- Dependabot's floor change.
- `b0bb7332`, the lock refresh from the new `dependabot-lock-refresh.yml` (run 50240776531).
- `b2a82b94`, a hand fix of that workflow's inline `cryptography==50.0.2` pin to `51.0.1`. Lint failed without it.

Verifier, with no access to the real key:
- `tests/test_data_crypt.py` passes 38/38 on Python 3.11 and 3.12 with 51.0.1.
- A file encrypted under 50.0.2 decrypts under 51.0.1, and the reverse also works, so the committed `.enc` files stay readable.
- cffi 2.1.1 in the lock satisfies 51.0.1's `cffi>=2.0.0`.

To merge, in PowerShell:

```
gh pr merge 4474 --squash --repo gaurav-gandhi-2411/gold-rate-tracker
```

After it merges, the next check-price run decrypts the data with 51.0.1. If decryption failed, the "Decrypt data" step of that run would fail, and the fix is to revert.

## DONE 2026-12-17: Worker redeployed by GG (~09:35Z); first `us_session` dispatch 17:30:27Z (run 50114540524), dedup held

## (record) READY 2026-12-17 (#4772 merged, `cedaeeda`): redeploy the Worker for the fourth dispatch window (17:15 UTC)

The deployed Worker still reports `"buildId": "worker-status-1-20261206"` with three windows. #4772 adds `us_session` at 17:15 UTC: the largest gap between window starts goes from 11 h 05 to 7 h 55 (the 12-15 clean-day failure fell in the old gap). Nothing changes until it is deployed. In PowerShell:

```
cd C:\Users\gaura\ml-projects\gold-rate-tracker; git switch master; git pull --ff-only;
npx wrangler deploy --config worker-deadman/wrangler.toml
```

Then paste the output of `https://gold-rate-tracker-deadman.gg5678g.workers.dev/status` (it should show `"buildId": "worker-status-2-20261217"` and four `windows`), or reply "Deployed". CC then checks the first 17:15 UTC window.

## DONE 2026-12-17: #4760 merged by GG (Monday starter for the IBJA store counts); Tanishq tasks re-registered (PT30M)

## (record) READY 2026-12-17 (#4760): check-price starts the weekly IBJA store counts on Mondays

Why it is yours: it edits `.github/workflows/check-price.yml` (3 lines in the existing "Start the dated look and read workflows" step), and your brief of 12-17 keeps check-price changes for you. Both merge gates passed and all checks are green.
1. Open https://github.com/gaurav-gandhi-2411/gold-rate-tracker/pull/4760 and read **Files changed**: on Mondays after 07:10Z, if `ibja-store-counts.yml` has no run that day that succeeded or is running, the step starts it. The workflow only reads and prints counts.
2. Click **Squash and merge**, then **Confirm squash and merge**.
3. Nothing else: the first effect is Monday 2026-12-21.

## After the Tanishq network-wait PR merges (2026-12-17): two commands on the laptop (2 minutes)

The timed visits run `scripts\win\tanishq_dispatch.ps1` from your primary checkout (`C:\Users\gaura\ml-projects\gold-rate-tracker`), which was at `058354ef` (2026-12-07) when this was written, so a merged change does nothing until that checkout is pulled. The tasks also keep the 10-minute run limit they were registered with, which would kill the new 15-minute network wait, so they must be registered again. CC does not touch your checkout or Task Scheduler.
1. In PowerShell: `git -C C:\Users\gaura\ml-projects\gold-rate-tracker pull --ff-only` (your uncommitted `.claude\settings.local.json` is not affected by a fast-forward).
2. Then: `C:\Users\gaura\ml-projects\gold-rate-tracker\scripts\win\register_tanishq_tasks.ps1` (it replaces the existing tasks; `-DryRun` first if you want to see them).
3. Check: `Get-ScheduledTask -TaskPath '\GoldRateTracker\' | Select-Object -First 1 | ForEach-Object { $_.Settings.ExecutionTimeLimit }` should print `PT30M`.

## DONE 2026-12-14: #4674 (ADR 082 forward shadow) merged by GG; first shadow entries logged 12-14 23:00Z

## (record) READY 2026-12-14 (DRAFT #4674, ADR 082): merge the forward shadow, as early as you can

Why a draft: it is 1,434 lines and edits `check-price.yml` and `analysis.yml`, so merge-gate 3 fails by design (the same as #4663). Nothing it adds can change the live forecast: the new `check-price` step is `continue-on-error`, writes only an encrypted, gitignored `data/adr082_shadow.json`, and an isolation test shows the live files byte-identical after a run. Verifier report: items 1, 2, 4, 5 passed; the three test gaps it found are fixed in `da5dfa5c`.
Steps, in order:
1. Open https://github.com/gaurav-gandhi-2411/gold-rate-tracker/pull/4674 and check the **Files changed** tab: `ml/shadow_082.py` (the writer), `ml/experiment_family_082.py` (the frozen rule and hash), `docs/adr/082-forward-shadow-of-p4-and-premium-aware-bands.md`.
2. Wait until every required check is green, then **Ready for review**, then **Squash and merge**. Or tell CC and it will run the positive-check script, then hand you the button.
3. Forward days count from the first issue slot after the merge (the rule says 2026-12-14T18:00Z at the earliest). Every slot you miss before merging is a day the 15-day clock does not run, so earlier is better.

## DONE 2026-12-06: `CI_HEALTH_PAT` renewed (token-expiry run 47679119632 at 17:26Z: `CI_HEALTH_PAT: OK, expires 2027-12-05 (364 days left)`; `CI_MERGE_PAT: OK, expires 2027-10-14 (312 days left)`; VERIFIED). Nothing to do until 2027-11-05 (the 30-day page). The steps below are kept for next year.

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

## Overnight forecast trigger: token created and Worker deployed by GG 2026-12-06 (steps kept as the record; CC's proof of the first dispatch is logged in docs/AUTONOMY_LOG.md and is still pending the 22:45Z window)

Why: GitHub's own cron delivered the first `check-price` run after the US close a median of 168 min late over 2026-11-22..12-05 (worst 475 min; no run within 8 h on 2 of 14 days; VERIFIED, `scripts/after_close_delay.py`). That is what failed the clean days 12-03 and 12-04. The Worker `gold-rate-tracker-deadman` already wakes every 30 min on Cloudflare's clock; it now dispatches `check-price.yml` in three windows (22:45-00:15, 06:40-08:10 and 11:40-13:10 UTC) if no run has started since the window opened or one is not already queued or running. It does nothing without the token below. CC never sees the token.

Exact steps (10 minutes; after the PR carrying this section is merged, so the Worker code exists on master):
1. Open https://github.com/settings/personal-access-tokens/new (Fine-grained token).
2. Name: `CHECK_PRICE_DISPATCH`. Expiration: 1 year (note the date; the Worker logs one line and does nothing once it expires). Resource owner: your account.
3. Repository access: **Only select repositories**, choose only `gaurav-gandhi-2411/gold-rate-tracker`.
4. Repository permissions: **Actions: Read and write**. Leave everything else "No access" (Metadata read is added automatically). Click **Generate token** and copy it (shown once).
5. In a terminal at the repo root, run `npx wrangler secret put GITHUB_DISPATCH_TOKEN --config worker-deadman/wrangler.toml` and paste the token at the prompt.
6. **Deploy from master only.** First run `git switch master && git pull`, then `git branch --show-current` (it must print `master`; if it prints anything else, stop and fix that before deploying), then `npx wrangler deploy --config worker-deadman/wrangler.toml`. The existing 30-minute cron is reused; no new Cron Trigger is added. Why: on 2026-12-07 version `dc02a05d` was deployed from another branch (older Worker code) and the 12-06 22:45Z window failed; redeploying from master (version `d31640a4`, build `worker-status-1-20261206`) fixed it, and the first dispatch (07:30Z, window `ibja_am`, HTTP 204, run 47772345281, actor `gaurav-gandhi-2411`, title "Check Gold Price [dispatch: worker]") succeeded. After any deploy, `/status` must show `buildId` `worker-status-1-20261206` or newer.
7. Check, from 22:45 UTC the same day or the next window: `gh run list --workflow check-price.yml --limit 5 --json event,createdAt` shows a `workflow_dispatch` run within 30 min of the window opening when no earlier run did; or tell CC to check. The Worker's last dispatch is also in KV key `deadman:last_dispatch`.
Until this is done the gap stays open: clean days depend on GitHub's cron and the laptop dispatcher.

**READY 2026-12-07 (one command): redeploy the Worker with the status route.** The 12-06 22:45Z window FAILED: no check-price run was started by the Worker by 23:51Z (the latest run was the 20:16Z `github-actions[bot]` dispatch). CC cannot tell whether the deployed Worker is the new code, has the secret, or fired, because the deployed version has no status endpoint and CC holds no Cloudflare credential. #4417 (merged 12-07) adds a read-only `GET /status` and tags Worker dispatches with `source=worker`; the workflow that declares that input is merged first, so the order is safe. Run, at the repo root after `git pull`:
`npx wrangler deploy --config worker-deadman/wrangler.toml`
Then open `https://<your worker>.workers.dev/status` (the same URL the Worker already has): it shows `buildId` `worker-status-1-20261206`, `lastTick` (time and outcome, updated every 30 min) and `lastDispatch` (window, HTTP code). Tell CC the result, or CC reads the next dispatch's run title `Check Gold Price [dispatch: worker]`. If `lastTick` is missing 30 min after deploy the Worker is not running its cron; if `lastDispatch.httpStatus` is 401/403/404 the `GITHUB_DISPATCH_TOKEN` secret is wrong (repeat step 5).

Optional (DRAFT, your merge and install): claude-config PR https://github.com/gaurav-gandhi-2411/claude-config/pull/88 adds a PreToolUse guard that blocks `git switch` and `git checkout <branch>` while `git status --porcelain` is non-empty (allows clean-tree switches and `git checkout -- <path>`); 20 selftest cases, 614/614 pass. Install = merge #88, then `cd C:\Users\gaura\.claude; git pull; python scripts\hooks_selftest.py` (expect 614/614). `C:\Users\gaura\.claude` is the claude-config clone, so never copy files by hand. The repo-root `.wrangler/` (wrangler's local cache) is now in `.gitignore`, so the guard does not block your `git switch master` for that.

Optional: delete the GITHUB_PR_HEALTH_PAT token at https://github.com/settings/personal-access-tokens and run `npx wrangler secret delete GITHUB_PR_HEALTH_PAT --config worker-deadman/wrangler.toml`. (Checked by `git grep GITHUB_PR_HEALTH_PAT` on 2026-12-06: no executable code reads it; the Worker's PR-trigger-health channel stopped calling GitHub on 2026-11-06. Only comments, the README setup steps and tests that pass it as an unused value mention it, so the secret does nothing today.)

## Waiting on you, 2026-12-13

1. PR #4663 (draft, analysis-only): the P4/R4 scorer plus one `analysis.yml` option. It fails the merge gate only on gate 3 (the workflow file is not an analysis-only path; 503 reviewable lines). The run it enabled is already done from the branch and its results are merged (#4664). Merge it if you want the scorer on master (Merge button once checks are green), or close it; nothing depends on it.
2. Optional, unchanged: claude-config #88 (branch-switch guard; after merging, `cd C:\Users\gaura\.claude; git pull; python scripts\hooks_selftest.py`, expect 614/614).

## Decisions waiting for you (2026-11-25; nothing breaks while they wait)

1. ~~**ADR 076 look: the afternoon window passed.**~~ DECIDED 2026-11-29: you approved the ADR 078 design (CC implements it in stages; numbers frozen with a hash before any forward data is scored; live path only via rule v7). Nothing to do. Original note: Run 45653839030 (2026-11-25, unmodified, look day 2026-11-23): `after_afternoon_rate` passes on beta 1.0: change -22.6%, bootstrap 95% CI [-35.7, -6.3], n = 21, DM one-sided p = 0.0045, coverage 0.857 (Wilson 95% [0.654, 0.95]). Per ADR 076 point 4 the window is *eligible for an ADR 072 amendment, which is your decision* (new rule hash; the `after_us_close` question from ADR 066 must be settled there). CC did NOT promote anything and cannot. The morning window has no look yet (17 of 20 fixes). Recommendation: read the run's report (aggregates only) and decide whether to open the ADR 072 amendment; the look is final and cannot be re-run for a different answer. Deviation recorded: the look was due on Monday 2026-11-23 and was dispatched two days late (the workflow is manual); the script scores only entries logged before 00:00Z of that Monday, so the answer is the one a Monday run would have given.
2. ~~Two real price moves have no explanation on file~~ Done 2026-11-29: both are market moves (world gold in rupees -4.79% on 11-20 and -3.03% over 11-23..25), recorded with evidence in `data/price_move_explanations.json`. Nothing to do.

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
| 2 | Ask IBJA for written permission to publish its rate history | ADR 059: IBJA's API terms say publishing IBJA rates or history on a website needs written permission. The letter is drafted at the top of this file. The raw IBJA series is now encrypted in the repo (the metrics-history migration, #2651, is merged). |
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
