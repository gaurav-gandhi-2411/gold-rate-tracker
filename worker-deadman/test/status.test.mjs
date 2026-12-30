import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { BUILD_ID, buildStatus } from "../src/status.mjs";
import { maybeDispatchCheckPrice } from "../src/dispatch_check_price.mjs";
import worker from "../src/index.mjs";

const at = (iso) => Date.parse(iso);
const kv = () => {
  const m = new Map();
  return { get: async (k) => m.get(k) ?? null, put: async (k, v) => void m.set(k, v), m };
};
const gh = (iso, status = "completed") => ({ created_at: iso, status });
function mockGithub({ runs = [], listStatus = 200, dispatchStatus = 204 }) {
  return async (url) =>
    String(url).includes("/dispatches")
      ? { ok: dispatchStatus < 300, status: dispatchStatus }
      : { ok: listStatus === 200, status: listStatus, json: async () => ({ workflow_runs: runs }) };
}

test("status: build id has the pinned shape", () => {
  assert.match(BUILD_ID, /^worker-status-\d+-\d{8}$/);
});

test("status: lists all seven dispatch windows this build runs, with length and days (fixed config, no state)", async () => {
  const s = await buildStatus({}, at("2026-12-17T17:30:00Z"));
  assert.deepEqual(s.windows, [
    { name: "after_us_close", startUtc: "22:45", lengthMin: 90, days: "daily" },
    { name: "ibja_am", startUtc: "06:40", lengthMin: 90, days: "daily" },
    { name: "ibja_pm", startUtc: "11:40", lengthMin: 90, days: "daily" },
    { name: "us_session", startUtc: "17:15", lengthMin: 90, days: "daily" },
    { name: "shadow_am_0530", startUtc: "05:30", lengthMin: 60, days: "Mon-Fri" },
    { name: "shadow_pm_0830", startUtc: "08:30", lengthMin: 60, days: "Mon-Fri" },
    { name: "shadow_pm_1030", startUtc: "10:30", lengthMin: 60, days: "Mon-Fri" },
  ]);
  assert.equal(s.buildId, "worker-status-4-20261230");
});

test("status: a slot-window dispatch is reported under its own window name", async () => {
  const env = { GITHUB_DISPATCH_TOKEN: "t", DEADMAN_STATE: kv() };
  await maybeDispatchCheckPrice(env, mockGithub({ runs: [gh("2026-12-21T04:59:00Z")] }), at("2026-12-21T05:30:00Z"));
  const s = await buildStatus(env, at("2026-12-21T05:31:00Z"));
  assert.equal(s.lastTick.outcome, "dispatched");
  assert.equal(s.lastDispatch.window, "shadow_am_0530");
});

test("status: empty KV gives nulls, not an error; PR health is reported as retired", async () => {
  const s = await buildStatus({ DEADMAN_STATE: kv() }, at("2026-12-06T23:00:00Z"));
  assert.equal(s.lastTick, null);
  assert.equal(s.lastDispatch, null);
  assert.deepEqual(s.prHealth, { state: "retired", httpStatus: null });
  assert.equal(s.nowIso, "2026-12-06T23:00:00.000Z");
});

test("status: a dispatch tick shows the window, HTTP code and source, and a dedup tick shows why", async () => {
  const env = { GITHUB_DISPATCH_TOKEN: "ghp_SECRET_VALUE", DEADMAN_STATE: kv() };
  await maybeDispatchCheckPrice(env, mockGithub({ runs: [gh("2026-12-06T20:00:00Z")] }), at("2026-12-06T23:00:00Z"));
  let s = await buildStatus(env, at("2026-12-06T23:01:00Z"));
  assert.equal(s.lastTick.outcome, "dispatched");
  assert.equal(s.lastTick.window, "after_us_close");
  assert.deepEqual({ ...s.lastDispatch }, { atIso: "2026-12-06T23:00:00.000Z", window: "after_us_close", ok: true, httpStatus: 204, source: "worker" });
  await maybeDispatchCheckPrice(env, mockGithub({ runs: [gh("2026-12-06T23:00:30Z")] }), at("2026-12-06T23:30:00Z"));
  s = await buildStatus(env, at("2026-12-06T23:31:00Z"));
  assert.equal(s.lastTick.outcome, "a run already exists since the window opened");
  assert.equal(s.lastDispatch.atIso, "2026-12-06T23:00:00.000Z"); // the dispatch record is not overwritten by a dedup
});

test("status: a failed list and a failed dispatch carry their HTTP code, quietly", async () => {
  const warn = console.warn;
  console.warn = () => {};
  try {
    const env = { GITHUB_DISPATCH_TOKEN: "t", DEADMAN_STATE: kv() };
    await maybeDispatchCheckPrice(env, mockGithub({ listStatus: 403 }), at("2026-12-06T23:00:00Z"));
    let s = await buildStatus(env, at("2026-12-06T23:01:00Z"));
    assert.deepEqual({ ...s.lastTick }, { atIso: "2026-12-06T23:00:00.000Z", outcome: "list runs failed", window: null, httpStatus: 403 });
    await maybeDispatchCheckPrice(env, mockGithub({ dispatchStatus: 422 }), at("2026-12-06T23:30:00Z"));
    s = await buildStatus(env, at("2026-12-06T23:31:00Z"));
    assert.equal(s.lastDispatch.ok, false);
    assert.equal(s.lastDispatch.httpStatus, 422);
  } finally {
    console.warn = warn;
  }
});

test("status: no token configured is visible as an outcome (and still writes a tick)", async () => {
  const env = { DEADMAN_STATE: kv() };
  await maybeDispatchCheckPrice(env, mockGithub({}), at("2026-12-06T23:00:00Z"));
  assert.equal((await buildStatus(env, at("2026-12-06T23:00:00Z"))).lastTick.outcome, "no token configured");
});

test("status route: GET /status is unauthenticated, JSON, and leaks no secret, token, topic or body", async () => {
  const env = {
    TRIGGER_TOKEN: "TRIG_SECRET",
    GITHUB_DISPATCH_TOKEN: "ghp_SECRET_VALUE",
    GITHUB_PR_HEALTH_PAT: "ghp_OTHER_SECRET",
    NTFY_TOPIC: "my-private-topic",
    TELEGRAM_BOT_TOKEN: "tg_SECRET",
    DEADMAN_STATE: kv(),
  };
  await maybeDispatchCheckPrice(env, mockGithub({}), at("2026-12-06T23:00:00Z"));
  const resp = await worker.fetch(new Request("https://example.workers.dev/status"), env, {});
  assert.equal(resp.status, 200);
  assert.equal(resp.headers.get("content-type"), "application/json");
  assert.equal(resp.headers.get("cache-control"), "no-store");
  const text = await resp.text();
  for (const secret of ["TRIG_SECRET", "ghp_SECRET_VALUE", "ghp_OTHER_SECRET", "my-private-topic", "tg_SECRET"]) {
    assert.ok(!text.includes(secret), `leaked ${secret}`);
  }
  // `windows` added 2026-12-17: fixed dispatch config (names and UTC start times), no state or secret
  assert.deepEqual(Object.keys(JSON.parse(text)).sort(), ["buildId", "lastDispatch", "lastTick", "nowIso", "prHealth", "windows"]);
});

test("status route: makes no GitHub or other network call, and POST /status is not served", async () => {
  const realFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls++;
    throw new Error("no network allowed");
  };
  try {
    const ok = await worker.fetch(new Request("https://example.workers.dev/status"), { DEADMAN_STATE: kv() }, {});
    assert.equal(ok.status, 200);
    const post = await worker.fetch(new Request("https://example.workers.dev/status", { method: "POST" }), { TRIGGER_TOKEN: "t" }, {});
    assert.equal(post.status, 401); // falls through to the token gate
  } finally {
    globalThis.fetch = realFetch;
  }
  assert.equal(calls, 0);
});

test("the other route is unchanged: / without a token is still 401", async () => {
  const resp = await worker.fetch(new Request("https://example.workers.dev/"), { TRIGGER_TOKEN: "t" }, {});
  assert.equal(resp.status, 401);
});

test("check-price.yml declares the `source` input the Worker sends (an undeclared input is a 422)", () => {
  const wf = readFileSync(new URL("../../.github/workflows/check-price.yml", import.meta.url), "utf8");
  assert.match(wf, /workflow_dispatch:[\s\S]{0,200}inputs:\s*\r?\n\s+source:/);
});
