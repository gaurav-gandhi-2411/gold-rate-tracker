import { test } from "node:test";
import assert from "node:assert/strict";
import {
  WINDOWS,
  WINDOW_LENGTH_MIN,
  activeWindow,
  decideDispatch,
  latestWindowStart,
  maybeDispatchCheckPrice,
  windowStartUtc,
} from "../src/dispatch_check_price.mjs";
import worker from "../src/index.mjs";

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

test("fourth window: us_session opens 17:15 UTC for 90 min, after ibja_pm and before the US close", () => {
  assert.deepEqual(
    WINDOWS.map((w) => [w.name, windowStartUtc(w)]),
    [["after_us_close", "22:45"], ["ibja_am", "06:40"], ["ibja_pm", "11:40"], ["us_session", "17:15"]],
  );
  assert.equal(activeWindow(at("2026-12-17T17:14:00Z")), null);
  assert.equal(activeWindow(at("2026-12-17T17:15:00Z")).name, "us_session");
  assert.equal(activeWindow(at("2026-12-17T18:44:00Z")).name, "us_session");
  assert.equal(activeWindow(at("2026-12-17T18:45:00Z")), null); // 90 min: closed, never chased
});

test("fourth window: no two windows overlap, so a tick is in at most one", () => {
  for (const gap of startGaps(WINDOWS)) assert.ok(gap > WINDOW_LENGTH_MIN, `gap ${gap} min overlaps`);
});

test("max gap: the largest gap between guaranteed window starts is under 8 h (it was 11 h 05)", () => {
  const gaps = startGaps(WINDOWS);
  assert.equal(Math.max(...gaps), 7 * 60 + 55); // 22:45 -> 06:40, fixed by the US close and the IBJA AM fix
  assert.ok(Math.max(...gaps) < 8 * 60);
  const before = startGaps(WINDOWS.filter((w) => w.name !== "us_session"));
  assert.equal(Math.max(...before), 11 * 60 + 5); // the stretch that failed 2026-12-15
});

test("max gap, worst case with ticks: still under the clean-day 9 h limit", () => {
  // Worst case: window A is satisfied by a run created the minute it opens (so the Worker never
  // dispatches in A), and window B's guaranteed dispatch comes at its first :00/:30 tick at or after
  // its start. Nothing else runs in between (GitHub cron and the laptop both silent, as on 12-15).
  const s = WINDOWS.map((w) => w.startMinuteUtc).sort((a, b) => a - b);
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
  const old = WINDOWS.filter((w) => w.name !== "us_session");
  assert.equal(decideDispatch(at("2026-12-15T17:30:00Z"), runs, old).reason, "outside every window");
});

test("fourth window: same dedup as the others (any run since 17:15, or one in flight, stops it)", () => {
  const now = at("2026-12-17T17:30:00Z");
  assert.equal(decideDispatch(now, [run("2026-12-17T17:16:00Z")]).dispatch, false); // e.g. a late GitHub cron
  assert.equal(decideDispatch(now, [run("2026-12-17T16:40:00Z", "in_progress")]).dispatch, false);
  assert.equal(decideDispatch(now, [run("2026-12-17T16:40:00Z")]).dispatch, true); // before the window only
  assert.equal(decideDispatch(now, null).dispatch, false); // unusable list: fail closed
});
