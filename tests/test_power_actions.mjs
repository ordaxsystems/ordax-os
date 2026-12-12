import test from "node:test";
import assert from "node:assert/strict";

import {
  POWER_ACTIONS_SCHEMA,
  assertPowerActionsPort,
  isPowerActionSupported,
  validatePowerActionsSnapshot,
} from "../system/contracts/power-actions.mjs";
import { createNativePowerActions } from "../system/adapters/native/power-actions.mjs";
import {
  createNativeUpdateWatcher,
  shouldReloadForUpdate,
} from "../system/adapters/native/update-runtime.mjs";

function flushAsyncWork() {
  return new Promise((resolve) => setImmediate(resolve));
}

test("power action contract normalizes supported actions", () => {
  const snapshot = validatePowerActionsSnapshot({ supportedActions: ["restart", "shutdown"] });
  assert.deepEqual(snapshot.supportedActions, ["restart", "shutdown"]);
  assert.equal(isPowerActionSupported(snapshot, "restart"), true);
  assert.equal(isPowerActionSupported(snapshot, "shutdown"), true);
});

test("power action contract rejects unknown and duplicate actions", () => {
  assert.throws(
    () => validatePowerActionsSnapshot({ supportedActions: ["restart", "restart"] }),
    TypeError,
  );
  // Hibernate is a known action, advertised only with the capability
  // (disk state + usable swap + resume); unknown actions still reject.
  assert.deepEqual(
    validatePowerActionsSnapshot({ supportedActions: ["suspend", "hibernate"] }).supportedActions,
    ["suspend", "hibernate"],
  );
  assert.throws(
    () => validatePowerActionsSnapshot({ supportedActions: ["poweroff"] }),
    TypeError,
  );
});

test("power action port is schema checked", () => {
  const port = {
    schema: POWER_ACTIONS_SCHEMA,
    getSnapshot: () => ({ supportedActions: [] }),
    subscribe: () => () => {},
    execute: async () => {},
  };
  assert.equal(assertPowerActionsPort(port), port);
});

test("native power adapter acquires same-origin session and sends authenticated action", async () => {
  const requests = [];
  const fakeWindow = {
    async fetch(url, options = {}) {
      requests.push({ url, options });
      if (url === "/__ordax/native/session") {
        return {
          ok: true,
          status: 200,
          async json() {
            return {
              token: "01234567890123456789012345678901",
              supportedActions: ["restart", "shutdown"],
            };
          },
        };
      }
      if (url === "/__ordax/native/power") {
        return { ok: true, status: 202 };
      }
      throw new Error(`unexpected URL ${url}`);
    },
  };

  const port = await createNativePowerActions(fakeWindow);
  assert.deepEqual(port.getSnapshot().supportedActions, ["restart", "shutdown"]);
  await port.execute("restart");

  assert.equal(requests.length, 2);
  assert.equal(requests[0].url, "/__ordax/native/session");
  assert.equal(requests[0].options.credentials, "same-origin");
  assert.equal(requests[1].url, "/__ordax/native/power");
  assert.equal(requests[1].options.method, "POST");
  assert.equal(requests[1].options.headers["X-OrdaX-Power-Token"], "01234567890123456789012345678901");
  assert.deepEqual(JSON.parse(requests[1].options.body), { action: "restart" });
  await assert.rejects(() => port.execute("hibernate"), TypeError);
});

test("native power adapter refreshes a rotated session once on auth rejection", async () => {
  const requests = [];
  let sessionReads = 0;
  let powerWrites = 0;
  const fakeWindow = {
    async fetch(url, options = {}) {
      requests.push({ url, options });
      if (url === "/__ordax/native/session") {
        sessionReads += 1;
        const token = sessionReads === 1
          ? "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
          : "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
        return {
          ok: true,
          status: 200,
          async json() {
            return { token, supportedActions: ["restart", "shutdown"] };
          },
        };
      }
      if (url === "/__ordax/native/power") {
        powerWrites += 1;
        return powerWrites === 1
          ? { ok: false, status: 403 }
          : { ok: true, status: 202 };
      }
      throw new Error(`unexpected URL ${url}`);
    },
  };

  const port = await createNativePowerActions(fakeWindow);
  await port.execute("restart");

  assert.equal(sessionReads, 2);
  assert.equal(powerWrites, 2);
  assert.equal(requests[1].options.headers["X-OrdaX-Power-Token"], "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa");
  assert.equal(requests[3].options.headers["X-OrdaX-Power-Token"], "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb");
});

test("native power adapter does not retry broker failures as authentication failures", async () => {
  let sessionReads = 0;
  let powerWrites = 0;
  const fakeWindow = {
    async fetch(url) {
      if (url === "/__ordax/native/session") {
        sessionReads += 1;
        return {
          ok: true,
          status: 200,
          async json() {
            return {
              token: "01234567890123456789012345678901",
              supportedActions: ["restart", "shutdown"],
            };
          },
        };
      }
      if (url === "/__ordax/native/power") {
        powerWrites += 1;
        return { ok: false, status: 503 };
      }
      throw new Error(`unexpected URL ${url}`);
    },
  };

  const port = await createNativePowerActions(fakeWindow);
  await assert.rejects(() => port.execute("restart"), /Native power action failed: 503/);
  assert.equal(sessionReads, 1);
  assert.equal(powerWrites, 1);
});

test("native update policy reloads only a new live-safe source SHA", () => {
  assert.equal(
    shouldReloadForUpdate("aaa", { sourceSha: "bbb", applyMode: "reload" }),
    true,
  );
  assert.equal(
    shouldReloadForUpdate("aaa", { sourceSha: "aaa", applyMode: "reload" }),
    false,
  );
  assert.equal(
    shouldReloadForUpdate("aaa", { sourceSha: "bbb", applyMode: "surface-restart" }),
    false,
  );
});

test("native update watcher turns a live-safe Git update into one page reload", async () => {
  const responses = [
    { sourceSha: "aaa", applyMode: "initial", status: "running" },
    { sourceSha: "bbb", applyMode: "reload", status: "applied" },
  ];
  let scheduled = null;
  let reloads = 0;

  const fakeWindow = {
    fetch: async () => ({
      ok: true,
      json: async () => responses.shift(),
    }),
    location: {
      reload() {
        reloads += 1;
      },
    },
    setTimeout(callback) {
      scheduled = callback;
      return 1;
    },
    clearTimeout() {},
  };

  const watcher = createNativeUpdateWatcher(fakeWindow, { intervalMs: 1 });
  await flushAsyncWork();
  assert.equal(watcher.getObservedSha(), "aaa");
  assert.equal(reloads, 0);

  scheduled();
  await flushAsyncWork();
  assert.equal(watcher.getObservedSha(), "bbb");
  assert.equal(reloads, 1);
  watcher.dispose();
});

test("old Surface never acknowledges the new SHA before reload", async () => {
  const oldSha = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
  const newSha = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
  const updates = [
    { sourceSha: oldSha, applyMode: "initial", status: "running", healthToken: "token-aaa" },
    { sourceSha: newSha, applyMode: "reload", status: "applied", healthToken: "token-bbb" },
  ];
  const healthPosts = [];
  let scheduled = null;
  let reloads = 0;

  const fakeWindow = {
    async fetch(url, options = {}) {
      if (url === "/__ordax/native/update") {
        return { ok: true, json: async () => updates.shift() };
      }
      if (url === "/__ordax/native/health") {
        healthPosts.push(JSON.parse(options.body));
        return { ok: true, status: 204 };
      }
      throw new Error(`unexpected URL ${url}`);
    },
    location: {
      href: `http://127.0.0.1:8765/composition/native/index.html?source=${oldSha}`,
      reload: () => { reloads += 1; },
    },
    setTimeout(callback) {
      scheduled = callback;
      return 1;
    },
    clearTimeout() {},
  };

  const watcher = createNativeUpdateWatcher(fakeWindow, { intervalMs: 1 });
  await flushAsyncWork();
  await watcher.markHealthy();
  assert.deepEqual(healthPosts, [{ sourceSha: oldSha }]);

  scheduled();
  await flushAsyncWork();
  await flushAsyncWork();

  assert.equal(reloads, 1);
  assert.deepEqual(healthPosts, [{ sourceSha: oldSha }]);
  watcher.dispose();
});

test("native watcher leaves host-restart updates to the system supervisor", async () => {
  const responses = [
    { sourceSha: "aaa", applyMode: "initial", status: "running" },
    { sourceSha: "bbb", applyMode: "surface-restart", status: "restarting" },
  ];
  let scheduled = null;
  let reloads = 0;

  const fakeWindow = {
    fetch: async () => ({ ok: true, json: async () => responses.shift() }),
    location: { reload: () => { reloads += 1; } },
    setTimeout(callback) {
      scheduled = callback;
      return 1;
    },
    clearTimeout() {},
  };

  const watcher = createNativeUpdateWatcher(fakeWindow, { intervalMs: 1 });
  await flushAsyncWork();
  scheduled();
  await flushAsyncWork();

  assert.equal(watcher.getObservedSha(), "bbb");
  assert.equal(reloads, 0);
  watcher.dispose();
});
