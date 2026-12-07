import { test } from "node:test";
import assert from "node:assert/strict";
import {
  WINDOWS,
  WINDOW_LENGTH_MIN,
  activeWindow,
  decideDispatch,
  latestWindowStart,
  maybeDispatchCheckPrice,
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
