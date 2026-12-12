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
