// The gold page asks for its first data files in <head>; common.js loadJSON takes each answer over, once.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { loadApp } from "./helpers/load_app.js";

const read = (f) => fs.readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
const SCRIPT = read("index.html").match(/<script>(\s*try \{\s*window\.earlyData[\s\S]*?)<\/script>/)[1];
const NOW = Date.parse("2027-01-04T06:00:00Z");
const answer = (body, ok = true) => ({ ok, status: ok ? 200 : 404, json: async () => body });

// Runs `fn` with loadJSON, the given head answers and a fetch that records what it is asked for.
async function withLoad(early, fn) {
  const asked = [];
  const app = loadApp({ nowMs: NOW, globals: { earlyData: early } }); // the page's own first load never gets an answer
  app.fetch = async (u) => { asked.push(u.split("?")[0]); return answer("later"); };
  try { return await fn(app.run("loadJSON"), asked); } finally { app.dispose(); }
}

test("the head asks for the files the main text waits for, each by the name app.js uses", () => {
  const asked = [];
  const window = {};
  const limits = [];
  vm.runInNewContext(SCRIPT, { window, Date, AbortSignal, fetch: (u, how) => { asked.push(u); limits.push(how); return Promise.resolve(); } });
  assert.ok(limits.every((how) => how === undefined), "no time limit in <head>: loadJSON sets it when the page asks");
  const app = read("app.js") + read("common.js");
  assert.deepEqual(Object.keys(window.earlyData), ["data/prices.json", "data/forecast.json", "data/ibja_derived_prices.json", "data/long_history_monthly.json"]);
  for (const u of Object.keys(window.earlyData)) assert.ok(new RegExp(`const \\w+_URL\\s*=\\s*"${u}"`).test(app), u);
  assert.ok(asked.every((u) => /^data\/\w+\.json\?t=\d+$/.test(u)), asked.join());
});

test("a fetch that throws, or a browser without one, stops nothing", () => {
  vm.runInNewContext(SCRIPT, { window: {}, Date });
  vm.runInNewContext(SCRIPT, { window: {}, Date, fetch: () => { throw new Error("no"); } });
});

test("the head's answer is used once; a refresh asks the server again", async () => {
  await withLoad({ "data/x.json": Promise.resolve(answer("early")) }, async (loadJSON, asked) => {
    assert.equal(await loadJSON("data/x.json"), "early");
    assert.deepEqual(asked, []);
    assert.equal(await loadJSON("data/x.json"), "later");
    assert.deepEqual(asked, ["data/x.json"]);
  });
});

test("a missing file is reported as before; a request that failed is asked again", async () => {
  const early = { "data/a.json": Promise.resolve(answer(null, false)), "data/b.json": Promise.reject(new Error("offline")) };
  early["data/b.json"].catch(() => {});
  await withLoad(early, async (loadJSON, asked) => {
    await assert.rejects(loadJSON("data/a.json"), /HTTP 404 for data\/a\.json/);
    assert.deepEqual(asked, []);
    assert.equal(await loadJSON("data/b.json"), "later");
    assert.deepEqual(asked, ["data/b.json"]);
  });
});

test("the time limit runs from when the page asks, for the answer and for its contents", async () => {
  const never = new Promise(() => {});
  let come;
  const late = new Promise((r) => { come = r; });
  await withLoad({ "data/a.json": never, "data/b.json": Promise.resolve({ ok: true, json: () => never }), "data/c.json": late }, async (loadJSON) => {
    await assert.rejects(loadJSON("data/a.json", 20), /Timed out after 20ms loading data\/a\.json/);
    await assert.rejects(loadJSON("data/b.json", 20), /Timed out after 20ms loading data\/b\.json/);
    const c = loadJSON("data/c.json", 5000);
    come(answer("in time"));
    assert.equal(await c, "in time");
  });
});

test("only the gold page asks early", () => {
  for (const p of ["silver", "hi/silver", "tools", "hi/tools"]) assert.ok(!read(`${p}/index.html`).includes("earlyData"), p);
  assert.ok(read("hi/index.html").includes("earlyData"));
});
