import { test } from "node:test";
import assert from "node:assert/strict";
import {
  WINDOWS,
  WINDOW_LENGTH_MIN,
  activeWindow,
  decideDispatch,
  latestWindowStart,
  maybeDispatchCheckPrice,
  windowLengthMin,
  windowStartUtc,
} from "../src/dispatch_check_price.mjs";
import worker from "../src/index.mjs";
import { readFileSync } from "node:fs";

const MIN = 60_000;
const at = (iso) => Date.parse(iso);
const run = (iso, status = "completed") => ({ createdAtMs: at(iso), status });

test("windows: US close opens 22:45 UTC and crosses midnight; outside any window is null", () => {
  assert.equal(activeWindow(at("2026-12-06T22:30:00Z")), null);
  assert.equal(activeWindow(at("2026-12-06T22:45:00Z")).name, "after_us_close");
  assert.equal(activeWindow(at("2026-12-07T00:10:00Z")).name, "after_us_close"); // 85 min after start, still inside
  assert.equal(activeWindow(at("2026-12-07T00:15:00Z")), null); // 90 min after: closed
  assert.equal(activeWindow(at("2026-12-07T06:45:00Z")).name, "ibja_am");
  assert.equal(activeWindow(at("2026-12-07T11:45:00Z")).name, "ibja_pm");
  assert.equal(activeWindow(at("2026-12-07T15:00:00Z")), null);
  assert.equal(latestWindowStart(WINDOWS[0], at("2026-12-07T00:10:00Z")), at("2026-12-06T22:45:00Z"));
});

test("decide: dispatches only when the window has no run since it opened and nothing is in flight", () => {
  const now = at("2026-12-06T23:00:00Z");
  assert.equal(decideDispatch(now, [run("2026-12-06T21:00:00Z")]).dispatch, true); // only a pre-window run
  assert.equal(decideDispatch(now, []).dispatch, true);
  assert.equal(decideDispatch(now, [run("2026-12-06T22:50:00Z")]).dispatch, false); // run since opening
  assert.equal(decideDispatch(now, [run("2026-12-06T20:00:00Z", "in_progress")]).dispatch, false);
  assert.equal(decideDispatch(now, [run("2026-12-06T20:00:00Z", "queued")]).dispatch, false);
  assert.equal(decideDispatch(at("2026-12-06T15:00:00Z"), []).dispatch, false); // outside a window
  assert.equal(decideDispatch(now, null).dispatch, false); // unusable list: fail closed, never dispatch blind
  assert.equal(decideDispatch(now, [{ createdAtMs: NaN, status: "completed" }]).dispatch, true); // bad row ignored
});

test("the window is bounded: a tick after it closes does not chase", () => {
  const closed = at("2026-12-06T22:45:00Z") + (WINDOW_LENGTH_MIN + 1) * MIN;
  assert.equal(decideDispatch(closed, []).dispatch, false);
});

function mockGithub({ runs, listStatus = 200, dispatchStatus = 204 }) {
  const calls = [];
  const fn = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method || "GET", body: init.body, auth: init.headers && init.headers.Authorization });
    if (String(url).includes("/dispatches")) return { ok: dispatchStatus < 300, status: dispatchStatus };
    return { ok: listStatus === 200, status: listStatus, json: async () => ({ workflow_runs: runs }) };
  };
  fn.calls = calls;
  return fn;
}
const kv = () => {
  const m = new Map();
  return { get: async (k) => m.get(k) ?? null, put: async (k, v) => void m.set(k, v), m };
};
const gh = (iso, status = "completed") => ({ created_at: iso, status });

test("tick: no token means no network call at all", async () => {
  const f = mockGithub({ runs: [] });
  const r = await maybeDispatchCheckPrice({}, f, at("2026-12-06T23:00:00Z"));
  assert.equal(r.dispatched, false);
  assert.equal(f.calls.length, 0);
});

test("tick: outside a window makes no network call", async () => {
  const f = mockGithub({ runs: [] });
  await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "x" }, f, at("2026-12-06T15:00:00Z"));
  assert.equal(f.calls.length, 0);
});

test("tick: in a window with no run it lists runs once, POSTs one dispatch to master, and logs it to KV", async () => {
  const f = mockGithub({ runs: [gh("2026-12-06T20:00:00Z")] });
  const state = kv();
  const r = await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "tok", DEADMAN_STATE: state }, f, at("2026-12-06T23:00:00Z"));
  assert.equal(r.dispatched, true);
  const posts = f.calls.filter((c) => c.method === "POST");
  assert.equal(posts.length, 1);
  assert.match(posts[0].url, /actions\/workflows\/check-price\.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(posts[0].body), { ref: "master", inputs: { source: "worker" } });
  assert.equal(posts[0].auth, "Bearer tok");
  assert.equal(JSON.parse(state.m.get("deadman:last_dispatch")).window, "after_us_close");
});

test("tick: dedups against a run that already started in the window (no POST)", async () => {
  const f = mockGithub({ runs: [gh("2026-12-06T22:50:00Z")] });
  const r = await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "tok" }, f, at("2026-12-06T23:15:00Z"));
  assert.equal(r.dispatched, false);
  assert.equal(f.calls.filter((c) => c.method === "POST").length, 0);
});

test("tick: failures are quiet: list 403, dispatch 403 and a thrown fetch never throw and never dispatch blind", async () => {
  const warn = console.warn;
  const lines = [];
  console.warn = (m) => lines.push(m);
  try {
    const a = await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "t" }, mockGithub({ runs: [], listStatus: 403 }), at("2026-12-06T23:00:00Z"));
    assert.equal(a.dispatched, false);
    const b = await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "t" }, mockGithub({ runs: [], dispatchStatus: 403 }), at("2026-12-06T23:00:00Z"));
    assert.equal(b.dispatched, false);
    const c = await maybeDispatchCheckPrice({ GITHUB_DISPATCH_TOKEN: "t" }, async () => { throw new Error("boom"); }, at("2026-12-06T23:00:00Z"));
    assert.equal(c.dispatched, false);
  } finally {
    console.warn = warn;
  }
  assert.equal(lines.length, 3); // one line each
});

test("scheduled(): runs the dispatch step alongside the dead-man check, and a dispatch problem does not fail the invocation", async () => {
  const realFetch = globalThis.fetch;
  const f = mockGithub({ runs: [], listStatus: 500 });
  const warn = console.warn;
  console.warn = () => {};
  try {
    globalThis.fetch = f;
    const promises = [];
    // No NTFY_TOPIC, so runCheck skips; only the dispatch step reaches the network. The real clock is
    // used, so whether a window is open varies: either way every promise must resolve.
    await worker.scheduled({}, { GITHUB_DISPATCH_TOKEN: "t" }, { waitUntil: (p) => promises.push(p) });
    assert.equal(promises.length, 2); // dispatch step + dead-man check
    await Promise.all(promises);
  } finally {
    globalThis.fetch = realFetch;
    console.warn = warn;
  }
});

// --- the fourth window (GG 2026-12-17) ---------------------------------------------------------------
const DAY_MIN = 24 * 60;
const TICK_MIN = 30; // wrangler.toml: crons = ["*/30 * * * *"], ticks at :00 and :30
const CLEAN_DAY_C1_LIMIT_MIN = 9 * 60; // scripts/clean_day.py C1: the forecast is at most 9 h old

/** Start-to-start gaps around the clock, in minutes, sorted by start. */
function startGaps(windows) {
  const s = windows.map((w) => w.startMinuteUtc).sort((a, b) => a - b);
  return s.map((x, i) => (i + 1 < s.length ? s[i + 1] - x : s[0] + DAY_MIN - x));
}

// The guarantees below are about the four DAILY windows; the two weekday-only ADR 082 slot windows
// (added 2026-12-20) only add runs on top of them and are tested further down.
const DAILY = WINDOWS.filter((w) => !w.weekdaysOnly);

test("fourth window: us_session opens 17:15 UTC for 90 min, after ibja_pm and before the US close", () => {
  assert.deepEqual(
    DAILY.map((w) => [w.name, windowStartUtc(w)]),
    [["after_us_close", "22:45"], ["ibja_am", "06:40"], ["ibja_pm", "11:40"], ["us_session", "17:15"]],
  );
  assert.equal(activeWindow(at("2026-12-17T17:14:00Z")), null);
  assert.equal(activeWindow(at("2026-12-17T17:15:00Z")).name, "us_session");
  assert.equal(activeWindow(at("2026-12-17T18:44:00Z")).name, "us_session");
  assert.equal(activeWindow(at("2026-12-17T18:45:00Z")), null); // 90 min: closed, never chased
});

test("no two windows overlap (each closes before the next opens), so a tick is in at most one", () => {
  const sorted = [...WINDOWS].sort((a, b) => a.startMinuteUtc - b.startMinuteUtc);
  sorted.forEach((w, i) => {
    const next = i + 1 < sorted.length ? sorted[i + 1].startMinuteUtc : sorted[0].startMinuteUtc + DAY_MIN;
    const gap = next - w.startMinuteUtc;
    assert.ok(gap > windowLengthMin(w), `${w.name} (${windowLengthMin(w)} min) overlaps the next window (${gap} min later)`);
  });
});

test("max gap: the largest gap between guaranteed window starts is under 8 h (it was 11 h 05)", () => {
  const gaps = startGaps(DAILY);
  assert.equal(Math.max(...gaps), 7 * 60 + 55); // 22:45 -> 06:40, fixed by the US close and the IBJA AM fix
  assert.ok(Math.max(...gaps) < 8 * 60);
  const before = startGaps(DAILY.filter((w) => w.name !== "us_session"));
  assert.equal(Math.max(...before), 11 * 60 + 5); // the stretch that failed 2026-12-15
});

test("max gap, worst case with ticks: still under the clean-day 9 h limit", () => {
  // Worst case: window A is satisfied by a run created the minute it opens (so the Worker never
  // dispatches in A), and window B's guaranteed dispatch comes at its first :00/:30 tick at or after
  // its start. Nothing else runs in between (GitHub cron and the laptop both silent, as on 12-15).
  const s = DAILY.map((w) => w.startMinuteUtc).sort((a, b) => a - b);
  const firstTick = (m) => Math.ceil(m / TICK_MIN) * TICK_MIN;
  const worst = s.map((a, i) => {
    const b = i + 1 < s.length ? s[i + 1] : s[0] + DAY_MIN;
    return firstTick(b) - a;
  });
  assert.equal(Math.max(...worst), 8 * 60 + 15); // 22:45 -> first tick 07:00
  assert.ok(Math.max(...worst) < CLEAN_DAY_C1_LIMIT_MIN);
});

test("12-15 replay: with the fourth window the Worker would have dispatched at 17:30Z", () => {
  // Real check-price run times on 2026-12-15 (gh run list): the last before the gap was the Worker's
  // 12:00:28Z ibja_pm dispatch; nothing ran until the Worker's 23:00:27Z after_us_close dispatch.
  const runs = ["02:06:18", "03:58:59", "05:20:31", "05:46:27", "07:00:27", "10:12:42", "12:00:28"].map((t) =>
    run(`2026-12-15T${t}Z`),
  );
  const d = decideDispatch(at("2026-12-15T17:30:00Z"), runs);
  assert.deepEqual(d, { dispatch: true, reason: "no run since the window opened", window: "us_session" });
  // the old three windows could not: 17:30Z was outside all of them
  const old = DAILY.filter((w) => w.name !== "us_session");
  assert.equal(decideDispatch(at("2026-12-15T17:30:00Z"), runs, old).reason, "outside every window");
});

test("fourth window: same dedup as the others (any run since 17:15, or one in flight, stops it)", () => {
  const now = at("2026-12-17T17:30:00Z");
  assert.equal(decideDispatch(now, [run("2026-12-17T17:16:00Z")]).dispatch, false); // e.g. a late GitHub cron
  assert.equal(decideDispatch(now, [run("2026-12-17T16:40:00Z", "in_progress")]).dispatch, false);
  assert.equal(decideDispatch(now, [run("2026-12-17T16:40:00Z")]).dispatch, true); // before the window only
  assert.equal(decideDispatch(now, null).dispatch, false); // unusable list: fail closed
});

// --- ADR 082 slot windows (GG 2026-12-20: "Worker, not cron") ----------------------------------------
// The frozen rule is read from its file, never copied: if ml/experiment_family_082.py ever changed, these
// tests would fail rather than silently test a stale copy. This PR changes no file under ml/.
const FROZEN = readFileSync(new URL("../../ml/experiment_family_082.py", import.meta.url), "utf8");
const NEXTFIX = readFileSync(new URL("../../ml/nextfix.py", import.meta.url), "utf8");
const frozenIssues = (kind) =>
  JSON.parse(new RegExp(`"${kind}": (\\[\\[-1, 22, 15\\](?:, \\[0, \\d+, \\d+\\])+\\])`).exec(FROZEN)[1]);
const LATENESS_MIN = Number(/"slot_lateness_minutes": (\d+)/.exec(FROZEN)[1]);
const publishMin = (kind) => {
  const m = new RegExp(`IBJA_${kind}_PUBLISH_UTC = \\((\\d+), (\\d+)\\)`).exec(NEXTFIX);
  return Number(m[1]) * 60 + Number(m[2]);
};
// Tick to shadow step, measured on real Worker dispatches: the run is created ~27 s after the tick
// (e.g. 2026-12-19 23:00:26Z) and `python -m ml.shadow_082` starts ~40 s into the job (run 50551046406:
// job 23:00:35Z, shadow 23:01:15Z). 15 min is a deliberately generous allowance for GitHub queueing.
const TICK_TO_SHADOW_MAX_MIN = 15;
const SLOT_WINDOWS = [
  ["AM", "shadow_am_0530", [0, 5, 30]],
  ["PM", "shadow_pm_0830", [0, 8, 30]],
  ["PM", "shadow_pm_1030", [0, 10, 30]],
];

test("slot windows: the frozen rule still has the three slots and the 90-min lateness these windows serve", () => {
  assert.equal(LATENESS_MIN, 90);
  assert.deepEqual(frozenIssues("AM"), [[-1, 22, 15], [0, 1, 0], [0, 3, 30], [0, 5, 30]]);
  assert.deepEqual(frozenIssues("PM"), [[-1, 22, 15], [0, 6, 30], [0, 8, 30], [0, 10, 30]]);
  for (const [kind, name, slot] of SLOT_WINDOWS) {
    const w = WINDOWS.find((x) => x.name === name);
    assert.ok(w, `${name} missing`);
    assert.ok(frozenIssues(kind).some((s) => JSON.stringify(s) === JSON.stringify(slot)));
    assert.equal(w.startMinuteUtc, slot[1] * 60 + slot[2], `${name} opens at its slot`);
    assert.equal(w.weekdaysOnly, true);
  }
});

test("slot windows: every weekday has two Worker ticks whose run logs the slot inside its frozen span", () => {
  // A slot S is logged by a run whose shadow step runs at `now` with 0 <= now - S <= 90 min and now before
  // the target fix (ml/shadow_082.py candidate_slots and `now >= ft_dt` -> logged_after_target).
  for (const [kind, name, slot] of SLOT_WINDOWS) {
    const target = publishMin(kind);
    for (let day = 21; day <= 31; day++) {
      const date = `2026-12-${String(day).padStart(2, "0")}`;
      const dow = new Date(`${date}T00:00:00Z`).getUTCDay();
      const S = at(`${date}T00:00:00Z`) + (slot[1] * 60 + slot[2]) * MIN;
      const ticks = [];
      for (let t = at(`${date}T00:00:00Z`); t < at(`${date}T00:00:00Z`) + DAY_MIN * MIN; t += TICK_MIN * MIN) {
        const w = activeWindow(t);
        if (w && w.name === name) ticks.push(t);
      }
      if (dow === 0 || dow === 6) {
        assert.equal(ticks.length, 0, `${name} must not run on ${date}`);
        continue;
      }
      assert.equal(ticks.length, 2, `${name} on ${date}`);
      for (const t of ticks) {
        const shadowLatest = t + TICK_TO_SHADOW_MAX_MIN * MIN;
        assert.ok(t >= S, "never before the slot");
        assert.ok(shadowLatest - S <= LATENESS_MIN * MIN, "inside the 90-min lateness");
        assert.ok(shadowLatest < at(`${date}T00:00:00Z`) + target * MIN, "before the target fix is published");
      }
    }
  }
});

test("slot windows: with GitHub cron and the laptop silent, the Worker dispatches at the slot tick, then dedups", () => {
  for (const [date, slotIso, retryIso, name] of [
    ["2026-12-21", "05:30", "06:00", "shadow_am_0530"],
    ["2026-12-21", "08:30", "09:00", "shadow_pm_0830"],
    ["2026-12-21", "10:30", "11:00", "shadow_pm_1030"],
  ]) {
    const runs = [run(`${date}T04:59:00Z`)]; // the last run before the slot (e.g. a late 04:37 cron)
    const first = decideDispatch(at(`${date}T${slotIso}:00Z`), runs);
    assert.deepEqual(first, { dispatch: true, reason: "no run since the window opened", window: name });
    runs.push(run(`${date}T${slotIso}:27Z`)); // the dispatched run
    assert.equal(decideDispatch(at(`${date}T${retryIso}:00Z`), runs).dispatch, false); // no second run
    // if the first dispatch failed (no run was created), the retry tick still dispatches
    assert.equal(decideDispatch(at(`${date}T${retryIso}:00Z`), runs.slice(0, 1)).dispatch, true);
  }
});

test("slot windows: a run created since the slot (laptop, late cron) satisfies the window; one in flight waits", () => {
  const now = at("2026-12-22T06:00:00Z");
  assert.equal(decideDispatch(now, [run("2026-12-22T05:46:00Z")]).dispatch, false); // laptop 05:46: it logs the slot
  assert.equal(decideDispatch(now, [run("2026-12-22T05:16:00Z")]).dispatch, true); // before the slot: does not
  assert.equal(decideDispatch(now, [run("2026-12-22T05:16:00Z", "in_progress")]).dispatch, false);
});

test("slot windows: weekends, and ticks just outside, are not in them; the daily windows are unchanged", () => {
  assert.equal(activeWindow(at("2026-12-19T05:30:00Z")), null); // Saturday
  assert.equal(activeWindow(at("2026-12-20T08:30:00Z")), null); // Sunday
  assert.equal(activeWindow(at("2026-12-21T05:29:00Z")), null);
  assert.equal(activeWindow(at("2026-12-21T05:30:00Z")).name, "shadow_am_0530");
  assert.equal(activeWindow(at("2026-12-21T06:29:00Z")).name, "shadow_am_0530");
  assert.equal(activeWindow(at("2026-12-21T06:30:00Z")), null); // the AM target time: closed
  assert.equal(activeWindow(at("2026-12-21T06:40:00Z")).name, "ibja_am");
  assert.equal(activeWindow(at("2026-12-21T08:29:00Z")), null);
  assert.equal(activeWindow(at("2026-12-21T09:29:00Z")).name, "shadow_pm_0830");
  assert.equal(activeWindow(at("2026-12-21T09:30:00Z")), null);
  assert.equal(activeWindow(at("2026-12-21T10:29:00Z")), null);
  assert.equal(activeWindow(at("2026-12-21T11:29:00Z")).name, "shadow_pm_1030");
  assert.equal(activeWindow(at("2026-12-21T11:30:00Z")), null); // the PM target time: closed
  assert.equal(activeWindow(at("2026-12-19T06:45:00Z")).name, "ibja_am"); // daily windows still run on Saturday
  assert.deepEqual(DAILY.map(windowLengthMin), [90, 90, 90, 90]);
});

test("free plan: still one cron trigger, and at most 2 extra list calls + 1 dispatch per slot window per weekday", () => {
  const toml = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
  assert.deepEqual([...toml.matchAll(/^crons = (\[.*\])$/gm)].map((m) => JSON.parse(m[1])), [["*/30 * * * *"]]);
  for (const [, name] of SLOT_WINDOWS) {
    assert.equal(windowLengthMin(WINDOWS.find((w) => w.name === name)) / TICK_MIN, 2); // two ticks a window
  }
});
