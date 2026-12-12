import test from "node:test";
import assert from "node:assert/strict";

import { recoverPreferenceRecord } from "../system/contracts/preference-store.mjs";
import { createNativePreferenceStore } from "../system/adapters/native/preferences.mjs";
import { createWebPreferenceStore } from "../system/adapters/web/preferences.mjs";
import { createSyncStateNamespaceRegistry } from "../system/services/sync/state-store-registry.mjs";
import { createPreferenceSyncRuntime } from "../system/services/sync/preference-runtime.mjs";

const CORRUPT_RECORD = {
  "appearance.theme": "dark",
  "regional.locale": "en-US",
  "future.thing": { nested: true },
  "future.scalar": "keep-me",
  "Bad Id!": "x",
};

test("preference recovery drops corrupt entries, keeps valid and future scalar ones", () => {
  assert.deepEqual(recoverPreferenceRecord(CORRUPT_RECORD), {
    "appearance.theme": "dark",
    "regional.locale": "en-US",
    "future.scalar": "keep-me",
  });
  assert.deepEqual(recoverPreferenceRecord("junk"), {});
  assert.deepEqual(recoverPreferenceRecord(null), {});
  assert.deepEqual(recoverPreferenceRecord([1, 2]), {});
});

test("Native preference store recovers per entry and preserves future data on save", async () => {
  const posts = [];
  const windowRef = {
    fetch: async (url, options = {}) => {
      if (options.method === "POST") {
        posts.push(JSON.parse(options.body));
        return { ok: true, status: 200, json: async () => ({}) };
      }
      return { ok: true, status: 200, json: async () => CORRUPT_RECORD };
    },
  };
  const store = await createNativePreferenceStore(windowRef);
  assert.equal(store.load()["appearance.theme"], "dark");
  assert.equal(store.load()["regional.locale"], "en-US");
  await store.save({ "appearance.theme": "light" });
  assert.deepEqual(posts[0], {
    "appearance.theme": "light",
    "regional.locale": "en-US",
    "future.scalar": "keep-me",
  });
});

test("Web preference store recovers per entry and preserves future data on save", () => {
  const backing = new Map([["ordax.preferences.v1", JSON.stringify(CORRUPT_RECORD)]]);
  const localStorage = {
    getItem: (key) => backing.get(key) ?? null,
    setItem: (key, value) => backing.set(key, value),
  };
  const store = createWebPreferenceStore({ localStorage });
  assert.equal(store.load()["appearance.theme"], "dark");
  assert.equal(store.save({ "appearance.theme": "light" }), true);
  assert.deepEqual(JSON.parse(backing.get("ordax.preferences.v1")), {
    "appearance.theme": "light",
    "regional.locale": "en-US",
    "future.scalar": "keep-me",
  });
});

test("one corrupt sync slot does not deny the other namespaces", () => {
  const root = {
    schema: "ordax.sync-state-store/1",
    scope: "device",
    load: () => JSON.stringify({
      $schema: "ordax.sync-state-container/1",
      slots: { appearance: "ok-payload", "Bad Key!": "x", memory: 42, other: "other-payload" },
    }),
    save: () => true,
  };
  const registry = createSyncStateNamespaceRegistry(root, { legacyNamespace: "appearance" });
  assert.equal(registry.open("appearance").load(), "ok-payload");
  assert.equal(registry.open("other").load(), "other-payload");
  assert.equal(registry.open("memory").load(), null);
});

test("future sync container degrades preference sync to session instead of breaking boot", () => {
  const root = {
    schema: "ordax.sync-state-store/1",
    scope: "device",
    load: () => JSON.stringify({ $schema: "unknown.sync-state/9", slots: {} }),
    save: () => { throw new Error("must never overwrite future container"); },
  };
  const registry = createSyncStateNamespaceRegistry(root, { legacyNamespace: "appearance" });
  const preferences = {
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({ "appearance.theme": "dark" }),
    set: () => {},
    subscribe: () => () => {},
  };
  const runtime = createPreferenceSyncRuntime(preferences, {
    createIdempotencyKey: () => "pref:test",
    syncStateStore: registry.open("appearance"),
  });
  assert.equal(runtime.getSnapshot().queuePersistence, "session");
  assert.equal(runtime.getSnapshot().pendingMutationCount, 0);
  runtime.destroy();
});
