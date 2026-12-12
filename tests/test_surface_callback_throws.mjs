import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { notifyCallbackListeners, subscribeWithInitialCall } from "../system/surface/ui/callback-listeners.mjs";
import { notifySurfaceRenderObservers } from "../system/surface/ui/render-observers.mjs";
import { createStoreViewLifecycle } from "../system/surface/ui/store-view-lifecycle.mjs";
import { createAuraConversationStore } from "../system/surface/workspace/lib/intelligence/conversation.mjs";
import { createLocaleProfile } from "../system/contracts/locale-profile.mjs";

const localization = {
  schema: "ordax.localization/2",
  getLocale: () => "pt-BR",
  getProfile: () => createLocaleProfile("pt-BR"),
  translate: (id) => id,
  subscribe: () => () => {},
};

test("a throwing listener blocks neither later listeners nor the committed operation", () => {
  const calls = [];
  const errors = [];
  notifyCallbackListeners(new Set([
    () => { calls.push("bad"); throw new Error("cb"); },
    (value) => calls.push(`good:${value}`),
  ]), (error) => errors.push(error.message), "state");
  assert.deepEqual(calls, ["bad", "good:state"]);
  assert.deepEqual(errors, ["cb"]);

  const store = createAuraConversationStore();
  // The store only commits turns for its bound scope (account/Space
  // isolation); bind before subscribing so the commit under test is the
  // record below, not the scope bind.
  store.bindScope("callback-throws-scope");
  const seen = [];
  const originalError = console.error;
  console.error = () => {};
  try {
    store.subscribe(() => { seen.push("bad"); throw new Error("cb"); });
    store.subscribe(() => seen.push("good"));
    assert.equal(
      store.record("oi", { text: "ola", engineId: "e", modelId: "m" }, "other-scope"),
      null, "a turn for another scope never lands in the bound one");
    const turn = store.record(
      "oi", { text: "ola", engineId: "e", modelId: "m" }, "callback-throws-scope");
    assert.equal(turn.id, 1);
    assert.deepEqual(seen, ["bad", "good"]);
    assert.equal(store.getSnapshot().length, 1);

    const lifecycle = createStoreViewLifecycle(localization);
    const targets = [];
    lifecycle.subscribeRender(() => { targets.push("bad"); throw new Error("cb"); });
    lifecycle.subscribeRender(() => targets.push("good"));
    lifecycle.setAppTarget("store", "apps");
    assert.deepEqual(targets, ["bad", "good"]);
    assert.equal(lifecycle.getAppTarget("store"), "apps");
    assert.throws(() => lifecycle.subscribeRender(null), TypeError);
  } finally { console.error = originalError; }
});

test("a throwing reporter cannot break the remaining listeners", () => {
  const calls = [];
  notifySurfaceRenderObservers(new Set([
    () => { throw new Error("observer"); },
    () => calls.push("good"),
  ]), () => { throw new Error("reporter"); });
  assert.deepEqual(calls, ["good"]);
  assert.throws(() => notifyCallbackListeners([], null), TypeError);
});

test("subscribe whose immediate call throws leaks no subscription", () => {
  const listeners = new Set();
  assert.throws(
    () => subscribeWithInitialCall(listeners, () => { throw new Error("first"); }),
    /first/,
  );
  assert.equal(listeners.size, 0);
  const calls = [];
  const unsubscribe = subscribeWithInitialCall(listeners, (value) => calls.push(value), "now");
  assert.deepEqual(calls, ["now"]);
  unsubscribe();
  assert.equal(listeners.size, 0);
});

test("inventory: no owner publishes to listeners outside the single owner", () => {
  const roots = ["system/surface/ui", "system/surface/workspace"];
  const offenders = [];
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const file = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(file);
      else if (/\.(mjs|js|ts|tsx)$/.test(entry.name)
        && !file.endsWith("callback-listeners.mjs")) {
        const source = fs.readFileSync(file, "utf8");
        if (/for \(const (listener|observer|callback|subscriber) of/.test(source)) {
          offenders.push(file);
        }
      }
    }
  };
  roots.forEach(walk);
  assert.deepEqual(offenders, []);
});
