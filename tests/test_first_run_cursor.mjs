import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import {
  FIRST_RUN_CURSOR_SCHEMA,
  safeFirstRunResumeStep,
  validateFirstRunCursor,
} from "../system/contracts/first-run-cursor.mjs";
import { createNativeFirstRunCursor } from "../system/adapters/native/first-run-cursor.mjs";
import { FIRST_RUN_STEP_IDS, getFirstRunStepIndex } from "../system/services/first-run/journey.mjs";

test("resume cursor never persists later-stage account/identity state", () => {
  for (const step of ["security", "privacy", "name", "ready"]) {
    assert.equal(safeFirstRunResumeStep(step), "account");
  }
  assert.equal(safeFirstRunResumeStep("regional"), "welcome");
  assert.equal(safeFirstRunResumeStep("network"), "network");
  assert.equal(safeFirstRunResumeStep("invalid"), "welcome");
  assert.throws(() => validateFirstRunCursor({
    schema: FIRST_RUN_CURSOR_SCHEMA, step: "privacy",
  }), /cursor/);
  assert.throws(() => validateFirstRunCursor({
    schema: FIRST_RUN_CURSOR_SCHEMA, step: "account", subjectId: "secret",
  }), /cursor/);
});

test("native cursor adapter uses single-owner same-origin bounded JSON", async () => {
  let state = {schema: FIRST_RUN_CURSOR_SCHEMA, step: "regional"};
  const calls = [];
  const windowRef = {async fetch(url, options) {
    calls.push({url, options});
    assert.equal(url, "/__ordax/native/first-run-cursor");
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");
    if (options.method === "POST") state = JSON.parse(options.body);
    return {ok: true, async json() {return state;}};
  }};
  const cursor = await createNativeFirstRunCursor(windowRef);
  assert.equal(cursor.load().step, "regional");
  assert.equal((await cursor.save("ready")).step, "account");
  assert.deepEqual(JSON.parse(calls.at(-1).options.body), {
    schema: FIRST_RUN_CURSOR_SCHEMA, step: "account",
  });
});

test("legacy or corrupt cursor payload resumes at welcome and keeps saving", async () => {
  let state = { schema: FIRST_RUN_CURSOR_SCHEMA, step: "ready" };
  const cursor = await createNativeFirstRunCursor({
    async fetch(url, options) {
      if (options.method === "POST") state = JSON.parse(options.body);
      return { ok: true, async json() { return state; } };
    },
  });
  assert.equal(cursor.load().step, "welcome");
  assert.equal((await cursor.save("network")).step, "network");
  assert.deepEqual(state, { schema: FIRST_RUN_CURSOR_SCHEMA, step: "network" });
});

test("cancelled cursor bootstrap GET resumes at welcome and keeps the write port", async () => {
  const controller = new AbortController();
  let initialRead = null;
  let state = null;
  const pending = createNativeFirstRunCursor({
    fetch(path, options) {
      if (options.method === "POST") {
        state = JSON.parse(options.body);
        return Promise.resolve({ ok: true, async json() { return state; } });
      }
      initialRead = { path, options };
      return new Promise((resolve, reject) => {
        options.signal.addEventListener("abort", () => reject(options.signal.reason), { once: true });
      });
    },
  }, { signal: controller.signal });
  assert.equal(initialRead?.path, "/__ordax/native/first-run-cursor");
  assert.equal(initialRead.options.method, "GET");
  assert.equal(initialRead.options.signal, controller.signal);
  controller.abort(new Error("Optional Native cursor read deadline"));
  // The deadline costs the checkpoint, not the session: the port still
  // exists and checkpoints progress from welcome onward.
  const cursor = await pending;
  assert.equal(cursor.load().step, "welcome");
  assert.equal((await cursor.save("network")).step, "network");
  assert.deepEqual(state, { schema: FIRST_RUN_CURSOR_SCHEMA, step: "network" });
});

test("cursor bootstrap host error resumes at welcome and keeps saving", async () => {
  let state = null;
  const cursor = await createNativeFirstRunCursor({
    async fetch(url, options) {
      if (options.method === "POST") {
        state = JSON.parse(options.body);
        return { ok: true, async json() { return state; } };
      }
      return { ok: false, status: 503, async json() { return {}; } };
    },
  });
  assert.equal(cursor.load().step, "welcome");
  assert.equal((await cursor.save("account")).step, "account");
  assert.deepEqual(state, { schema: FIRST_RUN_CURSOR_SCHEMA, step: "account" });
});

test("native First Run retains independent cursor and durable completion contract", async () => {
  const native = await readFile(new URL("../system/composition/native/main.mjs", import.meta.url), "utf8");
  const contract = JSON.parse(await readFile(new URL("../docs/contracts/first-run.json", import.meta.url), "utf8"));
  assert.equal(contract.resume_cursor.resume_later_steps_at_account, true);
  assert.equal(contract.resume_cursor.native_read_deadline_ms, 5000);
  assert.equal(contract.resume_cursor.saves_serialized_by_port_owner, true);
  assert.equal(contract.resume_cursor.completion_receipt_unchanged, true);
  assert.match(native, /const firstRunOptionalReadSignal = AbortSignal\.timeout\(5000\)/);
  assert.match(native, /createNativeFirstRunCursor\(window, \{ signal: firstRunOptionalReadSignal \}\)/);
});

test("bounded resume indices derive from the canonical Native journey", () => {
  assert.equal(getFirstRunStepIndex(safeFirstRunResumeStep("ready")), getFirstRunStepIndex("account"));
  for (const [index, step] of FIRST_RUN_STEP_IDS.entries()) {
    assert.equal(getFirstRunStepIndex(step), index);
  }
  assert.throws(() => getFirstRunStepIndex("unknown"), /Unknown first-run step/);
});

test("cursor saves are serialized so a held older write cannot overwrite a newer step", async () => {
  let state = { schema: FIRST_RUN_CURSOR_SCHEMA, step: "welcome" };
  const posts = [];
  let releaseFirst;
  const firstHeld = new Promise((resolve) => { releaseFirst = resolve; });
  let postCount = 0;
  const windowRef = { async fetch(url, options) {
    if (options.method === "GET") return { ok: true, async json() { return state; } };
    postCount += 1;
    const body = JSON.parse(options.body);
    posts.push(body.step);
    if (postCount === 1) await firstHeld;
    state = body;
    return { ok: true, async json() { return state; } };
  } };
  const cursor = await createNativeFirstRunCursor(windowRef);
  const older = cursor.save("network");
  const newer = cursor.save("account");
  await new Promise((resolve) => setTimeout(resolve, 10));
  // The newer write has not started while the older POST is held.
  assert.deepEqual(posts, ["network"]);
  releaseFirst();
  await Promise.all([older, newer]);
  assert.deepEqual(posts, ["network", "account"]);
  assert.equal(state.step, "account");
  assert.equal(cursor.load().step, "account");
});
