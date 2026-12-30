// Overnight / IBJA trigger for check-price.yml (GG 2026-12-06, item 2b).
//
// Why: GitHub's own cron delivered a first check-price run after the US close (22:15 UTC) only
// 32-475 min late over 2026-11-22..12-05, and none within 8 h on 2 of 14 days (see
// docs/AUTONOMY_LOG.md, scripts/after_close_runs.py). This Worker already wakes every 30 min on
// Cloudflare's scheduler, so it reuses that tick (no new Cron Trigger: the free plan allows 5 per
// account) and dispatches check-price.yml when a wanted window has no run yet.
//
// Windows are UTC and start a fixed offset after the event; a window is "satisfied" when ANY
// check-price run (any event) was created at or after its most recent start. Dedup is therefore
// against the real run list, not against our own memory: a laptop dispatch, a late GitHub cron run
// or an earlier tick of this Worker all count. A run queued or in progress counts as created.
// Everything fails quiet: one console line, never an exception (the dead-man channels must not
// be disturbed by this one), and no token means nothing happens at all.

export const WORKFLOW_FILE = "check-price.yml";
export const GITHUB_REPO = "gaurav-gandhi-2411/gold-rate-tracker";
export const DISPATCH_REF = "master";
export const KV_DISPATCH_KEY = "deadman:last_dispatch";
export const KV_TICK_KEY = "deadman:last_tick";
export const DISPATCH_SOURCE = "worker"; // the check-price.yml `source` input; names this Worker's runs
export const WINDOW_LENGTH_MIN = 90; // after its start, a window can still trigger; later it is skipped, not chased
const MINUTE = 60_000;

// startMinuteUtc = minutes after 00:00 UTC. Close 22:15 + 30 = 22:45 (after the data settles);
// IBJA AM 06:30 and PM 11:30 UTC + 10 min.
//
// us_session 17:15 (GG 2026-12-17): with only the first three, 11:40 to 22:45 was an 11 h 05 min stretch
// with no guaranteed run. On 2026-12-15 GitHub's cron delivered none of its 13:37/16:37/19:37/22:37
// slots and the laptop (a third trigger) was off, so the forecast went 11.0 h without a refresh
// (12:01Z to 23:01Z) against the clean-day 9 h limit. 17:15 splits that stretch into 5 h 35 + 5 h 30,
// leaving 22:45 -> 06:40 (7 h 55) as the largest gap between window starts; the tests pin the bound.
//
// shadow_am_0530 / shadow_pm_0830 (GG 2026-12-20, "Worker, not cron"): ADR 082's frozen issue slots
// AM 05:30Z and PM 08:30Z (ml/experiment_family_082.py params.issues) are logged only by a check-price
// run whose shadow step runs within slot_lateness_minutes (90) after the slot and before the target fix
// (AM 06:30Z, PM 11:30Z). GitHub's cron `37 1-22/3` has no run in either span, so those slots depended
// on the laptop. Each window opens AT its slot, so the tick at the slot time and the next one (+30 min)
// both fall inside the span: two chances, the second still 30 min before the AM target. Weekdays only,
// because the shadow logs a slot only for a weekday target fix (ml/shadow_082.py candidate_slots), and
// both targets are on the slot's own day. 60 min, not 90: a third tick (06:30) would be AM's target
// time, and the PM window keeps the same shape. No frozen rule changes; this only adds runs.
//
// shadow_pm_1030 (GG 2026-12-30, "the site updates at every issue slot the shadow uses"): the last PM slot, one
// hour before the fix, where the forecast's error is smallest. Over the 13 weekdays 2026-12-14..30 a check-price
// run started after 10:30Z and finished before the fix on 1. Same shape as 08:30: ticks 10:30 and 11:00.
export const WINDOWS = [
  { name: "after_us_close", startMinuteUtc: 22 * 60 + 45 },
  { name: "ibja_am", startMinuteUtc: 6 * 60 + 40 },
  { name: "ibja_pm", startMinuteUtc: 11 * 60 + 40 },
  { name: "us_session", startMinuteUtc: 17 * 60 + 15 },
  { name: "shadow_am_0530", startMinuteUtc: 5 * 60 + 30, lengthMin: 60, weekdaysOnly: true },
  { name: "shadow_pm_0830", startMinuteUtc: 8 * 60 + 30, lengthMin: 60, weekdaysOnly: true },
  { name: "shadow_pm_1030", startMinuteUtc: 10 * 60 + 30, lengthMin: 60, weekdaysOnly: true },
];

/** A window's length in minutes (WINDOW_LENGTH_MIN unless it sets its own). */
export function windowLengthMin(win) {
  return Number.isInteger(win.lengthMin) ? win.lengthMin : WINDOW_LENGTH_MIN;
}

/** "HH:MM" UTC of a window's start, for /status. */
export function windowStartUtc(win) {
  const h = Math.floor(win.startMinuteUtc / 60);
  const m = win.startMinuteUtc % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/** Most recent start (ms) of a window at or before nowMs. */
export function latestWindowStart(win, nowMs) {
  const d = new Date(nowMs);
  const todayStart = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) + win.startMinuteUtc * MINUTE;
  return todayStart <= nowMs ? todayStart : todayStart - 24 * 60 * MINUTE;
}

/** The window nowMs is inside (started within its length, on a weekday if it is weekday-only), or null. */
export function activeWindow(nowMs, windows = WINDOWS) {
  for (const w of windows) {
    const start = latestWindowStart(w, nowMs);
    if (nowMs - start >= windowLengthMin(w) * MINUTE) continue;
    const dow = new Date(start).getUTCDay(); // 0 Sunday .. 6 Saturday, of the day the window opened
    if (w.weekdaysOnly && (dow === 0 || dow === 6)) continue;
    return { ...w, startMs: start };
  }
  return null;
}

/**
 * Pure decision. runs: [{createdAtMs, status}] from the GitHub runs API (any order).
 * Returns { dispatch: boolean, reason, window }.
 */
export function decideDispatch(nowMs, runs, windows = WINDOWS) {
  const win = activeWindow(nowMs, windows);
  if (!win) return { dispatch: false, reason: "outside every window", window: null };
  if (!Array.isArray(runs)) return { dispatch: false, reason: "run list unavailable", window: win.name };
  const inFlight = runs.some((r) => r.status === "queued" || r.status === "in_progress" || r.status === "waiting" || r.status === "pending");
  if (inFlight) return { dispatch: false, reason: "a run is queued or in progress", window: win.name };
  const sinceStart = runs.some((r) => Number.isFinite(r.createdAtMs) && r.createdAtMs >= win.startMs);
  if (sinceStart) return { dispatch: false, reason: "a run already exists since the window opened", window: win.name };
  return { dispatch: true, reason: "no run since the window opened", window: win.name };
}

async function listRuns(fetchImpl, token) {
  const resp = await fetchImpl(
    `https://api.github.com/repos/${GITHUB_REPO}/actions/workflows/${WORKFLOW_FILE}/runs?per_page=10`,
    { headers: ghHeaders(token), signal: AbortSignal.timeout(10_000) },
  );
  if (!resp.ok) throw new Error(`list runs HTTP ${resp.status}`);
  const body = await resp.json();
  if (!body || !Array.isArray(body.workflow_runs)) throw new Error("list runs: unexpected shape");
  return body.workflow_runs.map((r) => ({ createdAtMs: Date.parse(r.created_at), status: r.status }));
}

function ghHeaders(token) {
  return {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "gold-rate-tracker-deadman-dispatch",
  };
}

/**
 * One tick. Returns a small result object (for tests and the KV log); never throws.
 * env.GITHUB_DISPATCH_TOKEN: fine-grained, Actions read+write on this repo only (docs/FOR_GG.md).
 */
export async function maybeDispatchCheckPrice(env, fetchImpl, nowMs) {
  const result = await dispatchTick(env, fetchImpl, nowMs);
  await recordTick(env, nowMs, result);
  return result;
}

/** Last tick, for the read-only /status route: only fixed strings and numbers, never a body or a token. */
async function recordTick(env, nowMs, result) {
  try {
    if (!env.DEADMAN_STATE) return;
    const tick = {
      atIso: new Date(nowMs).toISOString(),
      outcome: result.dispatched ? "dispatched" : result.skipped || "not dispatched",
      window: result.window || null,
      httpStatus: Number.isInteger(result.status) ? result.status : null,
    };
    await env.DEADMAN_STATE.put(KV_TICK_KEY, JSON.stringify(tick));
  } catch {
    // a status write must never disturb the tick
  }
}

async function dispatchTick(env, fetchImpl, nowMs) {
  try {
    if (!env.GITHUB_DISPATCH_TOKEN) return { dispatched: false, skipped: "no token configured" };
    if (!activeWindow(nowMs)) return { dispatched: false, skipped: "outside every window" };
    const runs = await listRuns(fetchImpl, env.GITHUB_DISPATCH_TOKEN);
    const decision = decideDispatch(nowMs, runs);
    if (!decision.dispatch) return { dispatched: false, skipped: decision.reason, window: decision.window };
    const resp = await fetchImpl(
      `https://api.github.com/repos/${GITHUB_REPO}/actions/workflows/${WORKFLOW_FILE}/dispatches`,
      {
        method: "POST",
        headers: { ...ghHeaders(env.GITHUB_DISPATCH_TOKEN), "Content-Type": "application/json" },
        // `source` is declared as a workflow_dispatch input in check-price.yml (it must be merged BEFORE
        // this Worker is deployed: GitHub rejects an undeclared input with HTTP 422). It names the run.
        body: JSON.stringify({ ref: DISPATCH_REF, inputs: { source: DISPATCH_SOURCE } }),
        signal: AbortSignal.timeout(10_000),
      },
    );
    const ok = resp.status === 204;
    const record = { atIso: new Date(nowMs).toISOString(), window: decision.window, ok, status: resp.status, source: DISPATCH_SOURCE };
    if (env.DEADMAN_STATE) await env.DEADMAN_STATE.put(KV_DISPATCH_KEY, JSON.stringify(record));
    if (!ok) console.warn(`dispatch check-price failed: HTTP ${resp.status}`);
    return { dispatched: ok, window: decision.window, status: resp.status };
  } catch (err) {
    console.warn(`dispatch check-price skipped: ${String(err && err.message ? err.message : err)}`);
    const m = /^list runs HTTP (\d{3})$/.exec(String(err && err.message));
    return m ? { dispatched: false, skipped: "list runs failed", status: Number(m[1]) } : { dispatched: false, skipped: "error" };
  }
}
