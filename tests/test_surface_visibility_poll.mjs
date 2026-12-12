import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";

import { createVisibilityPoll } from "../system/services/surface/visibility-poll.mjs";

function fakeDocument(visibilityState = "visible") {
  const listeners = new Set();
  return {
    visibilityState,
    addEventListener(type, listener) {
      if (type === "visibilitychange") listeners.add(listener);
    },
    removeEventListener(type, listener) {
      if (type === "visibilitychange") listeners.delete(listener);
    },
    setVisibility(next) {
      this.visibilityState = next;
      for (const listener of [...listeners]) listener();
    },
    listenerCount: () => listeners.size,
  };
}

function fakeTimers() {
  const active = new Map();
  let nextId = 1;
  return {
    setIntervalFn(callback, ms) {
      const id = nextId++;
      active.set(id, { callback, ms });
      return id;
    },
    clearIntervalFn(id) {
      active.delete(id);
    },
    tickAll() {
      for (const { callback } of [...active.values()]) callback();
    },
    count: () => active.size,
  };
}

test("visibility poll runs once on return and never while hidden", () => {
  const documentObject = fakeDocument();
  const timers = fakeTimers();
  let runs = 0;
  const poll = createVisibilityPoll({
    documentObject,
    intervalMs: 5000,
    task: () => { runs++; },
    ...timers,
  });
  assert.equal(runs, 1, "initial visible run");
  assert.equal(timers.count(), 1);
  timers.tickAll();
  assert.equal(runs, 2);

  documentObject.setVisibility("hidden");
  assert.equal(timers.count(), 0, "interval cleared on hide");
  timers.tickAll();
  assert.equal(runs, 2, "no runs while hidden");

  documentObject.setVisibility("visible");
  assert.equal(runs, 3, "exactly one refresh on return, no burst");
  assert.equal(timers.count(), 1, "interval restarted");
  timers.tickAll();
  assert.equal(runs, 4);

  poll.destroy();
  assert.equal(timers.count(), 0);
  assert.equal(documentObject.listenerCount(), 0);
  documentObject.setVisibility("hidden");
  documentObject.setVisibility("visible");
  assert.equal(runs, 4, "destroyed poll stays silent");
});

test("visibility poll mounted hidden waits for the first visible return", () => {
  const documentObject = fakeDocument("hidden");
  const timers = fakeTimers();
  let runs = 0;
  const poll = createVisibilityPoll({
    documentObject,
    intervalMs: 1000,
    task: () => { runs++; },
    ...timers,
  });
  assert.equal(runs, 0);
  assert.equal(timers.count(), 0);
  documentObject.setVisibility("visible");
  assert.equal(runs, 1);
  assert.equal(timers.count(), 1);
  poll.destroy();
});

function fakeEventTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, listener) {
      (listeners.get(type) ?? listeners.set(type, new Set()).get(type)).add(listener);
    },
    removeEventListener(type, listener) {
      listeners.get(type)?.delete(listener);
    },
    fire(type, event = {}) {
      for (const listener of [...(listeners.get(type) ?? [])]) listener(event);
    },
    listenerCount: (type) => listeners.get(type)?.size ?? 0,
  };
}

function fakeOneShotTimers() {
  const active = new Map();
  let nextId = 1;
  return {
    setTimeoutFn(callback, ms) {
      const id = nextId++;
      active.set(id, { callback, ms });
      return id;
    },
    clearTimeoutFn(id) {
      active.delete(id);
    },
    delays: () => [...active.values()].map(({ ms }) => ms),
    count: () => active.size,
  };
}

test("visibility poll refreshes and realigns on resume and persisted pageshow", () => {
  // Suspend/resume and bfcache returns never toggle visibilityState, but
  // the page's timers were frozen: the poll must treat the document
  // "resume" event and a persisted window "pageshow" as returns, drop the
  // stale pending wake-up and reschedule from the current time.
  const windowObject = fakeEventTarget();
  const documentObject = {
    visibilityState: "visible",
    defaultView: windowObject,
    ...fakeEventTarget(),
  };
  const timers = fakeOneShotTimers();
  let runs = 0;
  let delay = 60_000;
  const poll = createVisibilityPoll({
    documentObject,
    nextDelayMs: () => delay,
    task: () => { runs++; },
    ...timers,
  });
  assert.equal(runs, 1, "initial visible run");
  assert.deepEqual(timers.delays(), [60_000]);

  // A plain navigation pageshow is not a return from a frozen state.
  windowObject.fire("pageshow", { persisted: false });
  assert.equal(runs, 1);
  assert.deepEqual(timers.delays(), [60_000], "pending wake-up untouched");

  // Suspend/resume: wall clock moved on, the frozen timer is dropped and
  // the next wake-up is scheduled fresh (realigned), not left to land at
  // whatever offset the freeze left behind.
  delay = 12_000;
  documentObject.fire("resume");
  assert.equal(runs, 2, "exactly one refresh on resume");
  assert.deepEqual(timers.delays(), [12_000], "wake-up rescheduled from now");

  // A bfcache restore (persisted pageshow) is the same kind of return.
  delay = 30_000;
  windowObject.fire("pageshow", { persisted: true });
  assert.equal(runs, 3, "exactly one refresh on persisted pageshow");
  assert.deepEqual(timers.delays(), [30_000]);

  // Return signals while hidden must not run the task or arm a timer.
  documentObject.visibilityState = "hidden";
  documentObject.fire("resume");
  windowObject.fire("pageshow", { persisted: true });
  assert.equal(runs, 3);
  documentObject.visibilityState = "visible";

  poll.destroy();
  assert.equal(timers.count(), 0);
  assert.equal(documentObject.listenerCount("resume"), 0);
  assert.equal(windowObject.listenerCount("pageshow"), 0);
  documentObject.fire("resume");
  windowObject.fire("pageshow", { persisted: true });
  assert.equal(runs, 3, "destroyed poll stays silent");
});

test("every interval owner in ui/workspace is visibility-aware", () => {
  // Owners whose interval is a deadline/watchdog, not a poll: hiding must
  // not postpone them. Everything else must guard on visibility.
  const deadlineOwners = new Set([
    "system/surface/workspace/components/intelligence/session.tsx",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  ]);
  const roots = ["system/surface/ui", "system/surface/workspace"];
  const offenders = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (/\.(mjs|js|tsx|ts)$/.test(entry.name)) {
        const source = readFileSync(path, "utf8");
        if (!/setInterval/.test(source)) continue;
        if (deadlineOwners.has(path)) continue;
        if (!/visibilitychange|visibilityState|createVisibilityPoll/.test(source)) {
          offenders.push(path);
        }
      }
    }
  };
  for (const root of roots) walk(root);
  assert.deepEqual(offenders, []);
});
