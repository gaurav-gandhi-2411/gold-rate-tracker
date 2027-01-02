# Running this project with little attention

For GG. What runs by itself, what reaches you, what you must do and when, and what to do when something breaks. Times are UTC; IST is UTC + 5:30. Written 2026-12-30.

## 1. What runs by itself

| What | When | Where | If it stops |
|---|---|---|---|
| Prices and forecast (`check-price.yml`) | Every 3 hours by GitHub (often late), plus the Worker's windows below | GitHub | The page goes stale. You get one push after 9 hours |
| The Worker starts a price run if none has started | Daily 22:45, 06:40, 11:40, 17:15. Mon-Fri 05:30, 08:30, 10:30 | Cloudflare | GitHub's own schedule remains, hours late on some days |
| Tanishq's price (`scrape-tanishq-selfhosted.yml`) | 20:10, 02:00, 05:10, 05:40, 10:05, 14:20 | **Your laptop** | The top price ages, then the page shows the estimate from IBJA's rate |
| Background tests | Hourly model with each price run; ADR 082, 085, 086, 088 and 090 on their own schedules | GitHub | A test needs more days. Nothing a visitor sees changes |
| Dated looks (`adr076-look`, `adr077-look`, `adr082-look`; `w2-read` is done) | Daily; each prints counts until its day comes | GitHub | The look is later, never lost |
| Model scoring and the weekly tables | Sunday and Monday | GitHub | `docs/MODEL_STATUS.md` keeps its old date |
| Checks of the live site (`ci-health.yml`, `render-smoke.yml`) | Hourly, and every 6 hours | GitHub | The Worker still checks the forecast's age |
| Bot pull requests and package updates | Hourly sweep | GitHub | Pull requests wait. The site is not affected |

## 2. What reaches you

On your phone, and nothing else:
- the daily gold summary, about 14:35, and the Monday one;
- a page when visitors see an old or wrong price, and one more when it is fresh again;
- a page when only you can fix something: a token near its end date, or refused by GitHub.

Everything else goes to the ops log. A Claude session reads it, or you can: `python scripts/read_ops_log.py --days 7`.

## 3. What only you can do

| Duty | When | How |
|---|---|---|
| Laptop on and online | As often as you can. The six times above matter most | Closing the lid puts it to sleep |
| Renew `CI_MERGE_PAT` | **From 2027-09-14, before 2027-10-14** | `docs/FOR_GG.md`, Tokens. If it lapses, prices stop refreshing |
| Renew `CI_HEALTH_PAT` | **From 2027-11-05, before 2027-12-05** | The same steps. If it lapses, only a health check stops |
| Renew the Worker's token (`CHECK_PRICE_DISPATCH`) | About a year after 2026-12-06; GitHub shows the exact date | `docs/FOR_GG.md`, Tokens. If it lapses, the Worker's windows stop |
| Redeploy the Worker | Only when a merged change says so | From `master`: `git switch master; git pull --ff-only; npx wrangler deploy --config worker-deadman/wrangler.toml`. Then `/status` must show the new `buildId` |
| Answer the open decisions | When it suits you | `docs/FOR_GG.md` |

## 4. Look calendar

A look reads a background test once, exactly as its frozen rule says. Dates move when days are missed.

| Look | Expected | If it passes |
|---|---|---|
| Hourly model after the afternoon rate, first live check | At 10 live days (8 on 2026-12-30) | It stays. If it fails its limit, the model before it returns by itself |
| Narrower ranges (ADR 082) | About 2027-01-06 | Live, and the narrowing card turns on (you approved this) |
| Forecast P4 (ADR 082) | Three looks, at 60, 100 and 150 days (GG, 2027-01-01). Earliest 2027-03-12, 2027-05-07 and 2027-07-16. Not in force until GG chooses the boundaries and #5513 merges: until then the old look at 20 days still stands | It replaces the live forecast in the window where it passed. A fail is final only at 150 days. For the forecast made after the morning rate these looks decide alone (GG, 2026-12-31); ADR 087's test is only reported |
| Silver forecast (ADR 088) | About 2027-01-27 to 29 | The silver page shows it (you approved this) |
| ADR 085 | Early February | A result to read |
| Shop price estimate (ADR 086) | At 30 cases, at the latest 2027-04-30 | The estimate appears when Tanishq's price is old |
| Tanishq's last price moved by Malabar's change (ADR 090) | About the middle of May 2027, at the latest 2027-07-31 | It becomes the estimate shown when Tanishq's price is old (you approved this) |

A look that is due is announced in the daily summary. A Claude session then applies it with `scripts/apply_adr082_look.py` (ADR 082); the steps are in `docs/WEEKLY_ROUTINE.md`, section 8.

## 5. When something breaks

**The page shows an old price.**
1. Open https://github.com/gaurav-gandhi-2411/gold-rate-tracker/actions/workflows/check-price.yml. Is there a green run in the last 4 hours?
2. No run at all: click **Run workflow** on `master`. Then open the Worker's `/status` page: `lastTick` should be under an hour old.
3. Red runs: open the newest and read the red step. A 401 in "Sync data" means `CI_MERGE_PAT` has ended: renew it.
4. Green runs, old page: look for an open pull request titled "chore: update gold prices". Its failing check is the cause.

**Only Tanishq's price is old.** The laptop is off, or Tanishq refused the read. The page says how old the price is and falls back to the estimate. Turn the laptop on; the next visit fixes it.

**The page shows a wrong number.** Undo the last data commit: `docs/RUNBOOK.md`, "How to roll back a bad forecast.json commit". A forecast model that keeps missing is taken off by itself (ADR 068).

**A new feature looks wrong.** Set its line in `flags.js` to `false` in one pull request. Every feature since October has such a line.

**A jeweller asks to be removed.** `docs/RETAILER_TAKEDOWN.md`. One line in `config/retailers.json` stops the reading; about 30 minutes for Malabar, 1 to 3 hours for Tanishq.

**IBJA asks for the history to be removed.** In `flags.js`, set `silver_history` to `false`: the silver chart, table and cards go, and the next price run empties the public file (ADR 059, addendum of 2026-12-28).

**A pull request is merged and the site breaks.** GitHub, the merged pull request, **Revert**, then merge the revert. The site rebuilds in about 2 minutes.

## 6. If nobody touches it for months

The site keeps working while the tokens are valid and GitHub's schedules stay on. GitHub turns schedules off in a public repository after 60 days without activity; the bot commits several times a day, so this has not happened. What will age: package updates wait, looks are announced but not applied, and Tanishq's price depends on the laptop.
