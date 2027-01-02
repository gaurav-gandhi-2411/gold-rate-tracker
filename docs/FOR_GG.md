# For GG: what only your account or decision can clear

Open items only, most urgent first. What runs by itself and your dated duties are in `docs/MAINTENANCE_MODE.md`. Items that are done were removed on 2026-12-30; they are in this file's git history.

## Before 2027-01-08: P4's boundaries (pull request #5513, on hold)

You asked for three looks at P4 (60, 100 and 150 days), and for a stop if false passes exceed the allowed 5%. With the boundaries first written they do: 6.0% to 8.0% in the stress cases (run 53182251306).

| | As first written | Strict (recommended) |
|---|---|---|
| False passes, stress cases | 6.0% to 8.0% | 3.2% to 4.5% |
| Chance to see the backtest's effect by day 150 | 86.6% | 79.8% |

Reply "strict" and CC writes them into the rule with a new hash and merges #5513 when its checks are green. Until it merges, the old look at 20 days still stands and could run in the second half of January (INFERRED from the pace). Without an answer by 2027-01-08, CC prepares a stopgap that allows no P4 look before 60 days.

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
| 2 | Optional: close claude-config #74 | https://github.com/gaurav-gandhi-2411/claude-config/pull/74. Your #82 already fixes the same hook, more strictly. With main merged in, #74 changes nothing. Click **Close pull request**. |
| 3 | Optional: claude-config #75 (the merge gate refuses a downgrade) | https://github.com/gaurav-gandhi-2411/claude-config/pull/75. A Dependabot pull request that lowered a version once passed every gate. CC merged main into it on the laptop (selftest 639/639) but may not push there. Run `git -C C:/Users/gaura/ml-projects/claude-config-wt-work push origin fix/gate-1b-dependabot-downgrade:fix/gate-1b-dependabot-downgrade`, then merge it. |
| 4 | Optional: claude-config #78 (CC may delete its own scratch) | https://github.com/gaurav-gandhi-2411/claude-config/pull/78. Allows a delete only when it is one plain command and every path is inside the session's own scratchpad; anything else is decided as before. Main merged in on the laptop, selftest 708/708. Run `git -C C:/Users/gaura/ml-projects/claude-config-wt-work push origin feat/scratch-delete-allow:feat/scratch-delete-allow`, then merge it. Not known until merged: whether it also skips auto mode's own judgment. |
| 5 | Optional: claude-config #88 (no branch switch over unsaved edits) | https://github.com/gaurav-gandhi-2411/claude-config/pull/88. Main merged in on the laptop, selftest 646/646. Run `git -C C:/Users/gaura/ml-projects/claude-config-wt-work push origin feat/hook-guard-dirty-branch-switch:feat/hook-guard-dirty-branch-switch`, then merge it. |
| 6 | Price alerts for visitors: allow the speed test | On 2026-12-20 you chose Web Push if it fits the Worker's 10 ms limit, otherwise Telegram. That has to be measured on Cloudflare with a small test Worker, which needs your go-ahead. Reply "alerts test: yes" and CC prepares the exact deploy command. Nothing is built. `docs/design/PRICE_ALERTS.md`. |
| 7 | Old secret names in the Worker | In `worker-deadman/` run `npx wrangler secret list` and delete any name that is not one of these: `GITHUB_DISPATCH_TOKEN`, `GITHUB_PR_HEALTH_PAT`, `NTFY_TOPIC`, `TRIGGER_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. (Before 2026-12-31 this list lacked `GITHUB_DISPATCH_TOKEN`, which the Worker's windows need.) |
| 8 | Visitor counter | Open https://gold-rate-tracker.goatcounter.com: each visit should count once, with where it came from. Your own Edge sends "Do Not Track", so it is not counted. |
| 9 | Disk space on the laptop | The big items on 2026-11-14 were Docker's disk (67 GB), the `uv` cache (44 GB) and Ubuntu in WSL (27 GB). The steps are in this file's history: `git show 5b699b30:docs/FOR_GG.md`, section 3. |
