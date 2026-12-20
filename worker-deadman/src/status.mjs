// Read-only /status route (GG 2026-12-06): lets anyone verify the deployed Worker without Cloudflare
// credentials. It returns ONLY fixed, non-sensitive fields: build id, the last tick time and outcome,
// the last dispatch window / result / HTTP code, and the PR-health state. No tokens, topics, bodies,
// thresholds or secrets' presence flags are ever included, and the route makes no GitHub call, so a
// hit spends no API quota.

import { KV_DISPATCH_KEY, KV_TICK_KEY, WINDOWS, windowLengthMin, windowStartUtc } from "./dispatch_check_price.mjs";

// Hand-bumped on every Worker change (a test pins its shape). It is how a viewer tells which source
// is deployed: compare it with the value on master.
export const BUILD_ID = "worker-status-3-20261220";

async function readJson(env, key) {
  try {
    if (!env.DEADMAN_STATE) return null;
    const raw = await env.DEADMAN_STATE.get(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

const str = (v, max = 60) => (typeof v === "string" ? v.slice(0, max) : null);
const int = (v) => (Number.isInteger(v) ? v : null);

export async function buildStatus(env, nowMs) {
  const tick = await readJson(env, KV_TICK_KEY);
  const disp = await readJson(env, KV_DISPATCH_KEY);
  return {
    buildId: BUILD_ID,
    nowIso: new Date(nowMs).toISOString(),
    // The dispatch windows this build runs (fixed config, not state): lets anyone confirm a redeploy
    // picked up a window change without Cloudflare credentials.
    windows: WINDOWS.map((w) => ({
      name: w.name,
      startUtc: windowStartUtc(w),
      lengthMin: windowLengthMin(w),
      days: w.weekdaysOnly ? "Mon-Fri" : "daily",
    })),
    lastTick: tick
      ? { atIso: str(tick.atIso), outcome: str(tick.outcome), window: str(tick.window), httpStatus: int(tick.httpStatus) }
      : null,
    lastDispatch: disp
      ? { atIso: str(disp.atIso), window: str(disp.window), ok: disp.ok === true, httpStatus: int(disp.status), source: str(disp.source, 20) }
      : null,
    // The PR-trigger-health channel stopped calling GitHub on 2026-11-06 (owner decision, see index.mjs
    // runCheck), so there is no "last PR-health HTTP code" to report: stating that is the honest answer.
    prHealth: { state: "retired", httpStatus: null },
  };
}

export async function statusResponse(env, nowMs) {
  return new Response(JSON.stringify(await buildStatus(env, nowMs), null, 2), {
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
