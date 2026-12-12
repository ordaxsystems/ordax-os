import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { createIntelligenceClient } from "../system/surface/workspace/lib/intelligence/client.mjs";

// Stale-cache sweep trap: a presentation cache over a snapshot port must
// close the render/subscribe gap. React creates the client during render
// and subscribes after commit; a mutation in between emits to nobody, so
// subscribing must re-read the port and notify when the snapshot changed
// (the Store snapshot source already does this; Intelligence must too).

function intelligencePort() {
  let state = "ready";
  const listeners = new Set();
  return {
    schema: "ordax.intelligence/1",
    setState(next) { state = next; },
    emit() { for (const listener of [...listeners]) listener(); },
    getSnapshot() {
      return Object.freeze({
        schema: "ordax.intelligence/1",
        state,
        inferenceAvailable: state === "ready",
        engineId: "test-engine",
        modelId: "test-model",
        authority: "none",
        toolExecution: false,
      });
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    async respond() { throw new Error("unused"); },
  };
}

test("intelligence client closes the render/subscribe gap", () => {
  const port = intelligencePort();
  const client = createIntelligenceClient(port);
  assert.equal(client.getSnapshot().state, "ready");
  // Mutation after creation, before subscription: no listener exists yet.
  port.setState("degraded");
  let notified = 0;
  const release = client.subscribe(() => { notified += 1; });
  assert.equal(client.getSnapshot().state, "degraded",
    "cached snapshot must not present the pre-subscribe state as current");
  assert.ok(notified > 0, "subscriber must be told the snapshot changed");
  release();
});

test("intelligence client keeps identity and silence when nothing changed", () => {
  const port = intelligencePort();
  const client = createIntelligenceClient(port);
  const before = client.getSnapshot();
  let notified = 0;
  const release = client.subscribe(() => { notified += 1; });
  assert.equal(client.getSnapshot(), before);
  assert.equal(notified, 0);
  port.emit();
  assert.equal(notified, 0, "equivalent emission must not notify");
  port.setState("error");
  port.emit();
  assert.equal(client.getSnapshot().state, "error");
  assert.equal(notified, 1);
  release();
});

test("every workspace snapshot-cache owner re-reads on subscribe", () => {
  const owners = [
    "system/surface/workspace/lib/intelligence/client.mjs",
    "system/surface/workspace/lib/store/official.ts",
  ];
  for (const owner of owners) {
    const source = readFileSync(new URL(`../${owner}`, import.meta.url), "utf8");
    const subscribeBody = source.slice(source.indexOf("subscribe("));
    assert.match(subscribeBody, /render\/subscribe gap/,
      `${owner} must document and close the render/subscribe gap`);
  }
});
