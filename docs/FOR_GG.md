# For GG: what only your account or decision can clear

Open items only, most urgent first. What runs by itself and your dated duties are in `docs/MAINTENANCE_MODE.md`. Items that are done were removed on 2026-12-30; they are in this file's git history.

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

## DECISION: which price to show when the laptop is off

Built and switched off in https://github.com/gaurav-gandhi-2411/gold-rate-tracker/pull/5415. When Tanishq's price is old, the page can show Malabar's listed 22K rate, named and dated, with our estimate beside it.

Measured on stored history (run 52827361032; rupees per gram, average miss against Tanishq's next price):

| Tanishq's price is older than | Malabar's rate | Our estimate, shown today |
|---|---|---|
| 12 h | 61.2 | 59.8 |
| 24 h | 61.1 | 60.1 |
| 48 h | 60.7 | 60.3 |
| 72 h | 60.1 | 60.8 |

No difference was found between the two at any age. GitHub could read Malabar's rate on every one of 165 days. Its terms are not known: the usual terms addresses answered "Maintenance page" on 2026-12-30 and "404" on 2026-12-31. None found is not permission.

Merging #5415 changes nothing on the page; it only puts the switched-off code in place.

- (a) **Leave it off. CC's recommendation:** it adds a real shop's name, not accuracy, and the terms are unread. Leave #5415 open, or merge it if you may want the switch later.
- (b) Switch it on. Merge #5415 and reply "shop price: on"; CC opens a one-line pull request (`gold_shop_fallback: true` in `flags.js`) for you to merge. The takedown is one line in `config/retailers.json`.
- (c) Test something better first. Tanishq's last price, moved by Malabar's change since then, missed by 40.1 at 24 h. That figure was found after looking at the results, so it is only a lead: it needs a rule fixed in advance and new days. It can run next to (a). Reply "shop price: test" and CC registers it.

## Any time: send IBJA the permission request, or not

The letter is ready in `docs/IBJA_PERMISSION_LETTER.md`, with the addresses and how each statement was checked. CC has sent nothing and will not. Until IBJA answers, the silver history is published without permission, which you decided on 2026-12-28 (ADR 059).

## 0. Tokens (nothing to do until the date shown)

`token-expiry.yml` reads both dates every day. You get a push 30, 14 and 7 days before the end, and at once if GitHub refuses one.

| Token | Ends | Renew from | What stops if it lapses |
|---|---|---|---|
| `CI_MERGE_PAT` | 2027-10-14 | 2027-09-14 | Every data update: the price and forecast stop refreshing |
| `CI_HEALTH_PAT` | 2027-12-05 | 2027-11-05 | One health check: `ci-health` cannot read master's required checks |
| `CHECK_PRICE_DISPATCH` (in the Worker) | About 2027-12-06; GitHub shows the date | A month before | The Worker's seven windows. Not checked by `token-expiry.yml` |

To renew one:
1. Open https://github.com/settings/personal-access-tokens, click the token, then **Regenerate token**. It keeps its permissions. Copy it; it is shown once.
2. For the first two: open https://github.com/gaurav-gandhi-2411/gold-rate-tracker/settings/secrets/actions, click the pencil on the same name, paste, **Update secret**.
   For the Worker's: at the repo root run `npx wrangler secret put GITHUB_DISPATCH_TOKEN --config worker-deadman/wrangler.toml` and paste it there.
3. Check: `gh workflow run token-expiry.yml --ref master`, then its log shows the new date. For the Worker, `lastDispatch.httpStatus` on its `/status` page is 204 after the next window.

Never paste a token into a chat, an issue, a pull request or a file.

If a token must be made again: only this repository. `CI_HEALTH_PAT`: Administration read. `CHECK_PRICE_DISPATCH`: Actions read and write. `CI_MERGE_PAT`: Contents, Pull requests and Actions read and write (INFERRED from what it does; copy the old token's list).

## OPTIONAL, weekly, 2 minutes: Google Search Console

CC cannot read its data without your Google login. New properties usually show little for the first days.

1. Open https://search.google.com/search-console and choose the property `https://gaurav-gandhi-2411.github.io/gold-rate-tracker/`.
2. **Performance > Search results**, last 28 days. On the **Queries** tab, note the five queries with the most impressions, and any with many impressions but almost no clicks.
3. The **Pages** tab: is `/hi/` listed, and does it get impressions?
4. **Indexing > Pages**: are the main page and `/hi/` indexed? If not, note the reason it gives.
5. Paste what you noted into a CC session if you want titles or text changed because of it.

## 2. Optional (nothing waits for these)

| # | Item | Exact steps |
|---|---|---|
| 1 | The 8 contested Hindi strings | All Hindi wording is LLM consensus, not native review, and it is live. `docs/HINDI_CONTESTED.md`, "START HERE" table: the 8 strings that most need a native speaker. Reply with the choices (or "keep") and CC applies them. |
| 2 | Optional: merge claude-config #74 (the trailer-strip hook fix) | https://github.com/gaurav-gandhi-2411/claude-config/pull/74. The hook amended local master when a commit and a branch switch ran in one command (three times on 2026-10-22/23). It now amends only a commit that command just made on the same branch. Selftest 538/538 with the fix; the old hook fails the new bug case. CC does not merge claude-config PRs. |
| 3 | Optional: merge claude-config #75 (merge-gate gate 1b) | https://github.com/gaurav-gandhi-2411/claude-config/pull/75. #2790 passed every merge gate, because its title said "5 to 6" (an upgrade) and the downgrade showed only in the diff (`# v7.0.0` to `# v6.3.0`). `classify_semver_bump` already refuses a downgrade in a title, and gate 3b never ran (0 generated lines). The new gate 1b reads the version direction from a Dependabot PR's diff and fails if any pin goes down; it also fails if the diff cannot be fetched. Selftest 546/546; on the real patches it finds 23 downgrades in #2790 and none in #2791 or #2789. CC does not merge claude-config PRs. |
| 4 | Optional: merge claude-config #78 (let CC delete its own scratch) | https://github.com/gaurav-gandhi-2411/claude-config/pull/78 (draft). On 2026-10-30 auto mode denied CC's deletes of its own scratch (about 1 GB of throwaway test clones and verifier copies stayed on disk). A plain allow rule is unsafe: `rm -rf <scratch>/*` would also match extra arguments outside it. The PR adds a hook that allows a delete only when it is one plain command and every path resolves strictly inside the current session's own scratchpad (`%TEMP%\claude\<project>\<session>\scratchpad\`, taken from the hook's own session_id and transcript_path). It never allows another session's or another project's files. Anything else gets no opinion, so the existing guards and deny rules still decide; a hook allow cannot override a deny. Selftest 615/615, including the cases that must stay unallowed: another session's scratchpad, another project, the session folder outside `scratchpad`, paths outside, `..`, globs, chained commands, wrappers, and junctions pointing out. Subagents likely get no allow (safe; their transcript path has a different shape). It is 480 reviewable lines, over the ~400 limit, so it needs a human merge anyway. Unverified until merged: whether a hook allow also skips auto mode's own judgment. Try one scratch delete after merging. CC does not merge claude-config PRs. |
| 5 | Optional: review claude-config #88 (no branch switch over unsaved edits) | https://github.com/gaurav-gandhi-2411/claude-config/pull/88 (draft). A hook that stops `git switch` or `git checkout <branch>` while files have uncommitted changes. CC does not merge claude-config PRs. |
| 6 | Price alerts for visitors: allow the speed test | On 2026-12-20 you chose Web Push if it fits the Worker's 10 ms limit, otherwise Telegram. That has to be measured on Cloudflare with a small test Worker, which needs your go-ahead. Reply "alerts test: yes" and CC prepares the exact deploy command. Nothing is built. `docs/design/PRICE_ALERTS.md`. |
| 7 | Old secret names in the Worker | In `worker-deadman/` run `npx wrangler secret list` and delete any name that is not one of these: `GITHUB_DISPATCH_TOKEN`, `GITHUB_PR_HEALTH_PAT`, `NTFY_TOPIC`, `TRIGGER_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. (Before 2026-12-31 this list lacked `GITHUB_DISPATCH_TOKEN`, which the Worker's windows need.) |
| 8 | Visitor counter | Open https://gold-rate-tracker.goatcounter.com: each visit should count once, with where it came from. Your own Edge sends "Do Not Track", so it is not counted. |
| 9 | Disk space on the laptop | The big items on 2026-11-14 were Docker's disk (67 GB), the `uv` cache (44 GB) and Ubuntu in WSL (27 GB). The steps are in this file's history: `git show 5b699b30:docs/FOR_GG.md`, section 3. |
