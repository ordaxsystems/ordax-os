import assert from "node:assert/strict";
import test from "node:test";

import { createNativeBrowserFavoritesStore } from "../system/adapters/native/browser-favorites.mjs";
import { createNativeNotificationStore } from "../system/adapters/native/notifications.mjs";
import { createNativePersonalOrdaxStore } from "../system/adapters/native/personal-ordax.mjs";
import {
  PERSONAL_ORDAX_STORE_STATE_SCHEMA,
  createEmptyPersonalOrdaxStoreState,
} from "../system/contracts/personal-ordax-store.mjs";
import { MEMORY_SNAPSHOT_SCHEMA } from "../system/contracts/memory-store.mjs";
import { createWebMemoryStore } from "../system/adapters/web/memory.mjs";
import { createWebPreferenceStore } from "../system/adapters/web/preferences.mjs";
import { createWebSyncCheckpointStore } from "../system/adapters/web/sync-checkpoint.mjs";
import { createWebSyncStateStore } from "../system/adapters/web/sync-state.mjs";
import { createWebWorkspaceStore } from "../system/adapters/web/workspace.mjs";

// Storage whose reads are denied (private mode / host policy) while writes
// would succeed: the dangerous shape. An unreadable record is not an empty
// record, so a later save must never destroy the bytes it could not read.
function deniedReadWindow(values = new Map()) {
  return {
    values,
    localStorage: {
      getItem() {
        const error = new Error("denied");
        error.name = "SecurityError";
        throw error;
      },
      setItem(key, value) {
        values.set(key, String(value));
      },
      removeItem(key) {
        values.delete(key);
      },
    },
  };
}

function quotaWindow(values = new Map()) {
  return {
    values,
    localStorage: {
      getItem(key) {
        return values.has(key) ? values.get(key) : null;
      },
      setItem() {
        const error = new Error("quota");
        error.name = "QuotaExceededError";
        throw error;
      },
      removeItem(key) {
        values.delete(key);
      },
    },
  };
}

function workingWindow(values = new Map()) {
  return {
    values,
    localStorage: {
      getItem(key) {
        return values.has(key) ? values.get(key) : null;
      },
      setItem(key, value) {
        values.set(key, String(value));
      },
      removeItem(key) {
        values.delete(key);
      },
    },
  };
}

const FAVORITES_KEY = "ordax.native.browser-favorites.v1";
const FAVORITE_STATE = {
  nextOrdinal: 2,
  favorites: [{
    id: "favorite-1",
    url: "https://example.org/",
    title: "Example",
    createdAt: 1,
    updatedAt: 1,
  }],
};

test("unreadable favorites record is not overwritten by the next save", () => {
  const seed = workingWindow();
  assert.equal(createNativeBrowserFavoritesStore(seed).save(FAVORITE_STATE), true);
  const goodBytes = seed.values.get(FAVORITES_KEY);

  const denied = deniedReadWindow(seed.values);
  const store = createNativeBrowserFavoritesStore(denied);
  assert.deepEqual(store.load(), { nextOrdinal: 1, favorites: [] });
  assert.equal(store.save(store.load()), false);
  assert.equal(seed.values.get(FAVORITES_KEY), goodBytes);
});

test("save-first against unreadable favorites storage refuses instead of overwriting", () => {
  const seed = workingWindow();
  createNativeBrowserFavoritesStore(seed).save(FAVORITE_STATE);
  const goodBytes = seed.values.get(FAVORITES_KEY);

  const store = createNativeBrowserFavoritesStore(deniedReadWindow(seed.values));
  assert.equal(store.save({ nextOrdinal: 1, favorites: [] }), false);
  assert.equal(seed.values.get(FAVORITES_KEY), goodBytes);
});

test("unreadable notification entries and policy are not overwritten", () => {
  const seed = workingWindow();
  const seeded = createNativeNotificationStore(seed);
  seeded.save([]);
  seeded.savePolicy({ doNotDisturb: true, disabledSources: [] });
  const entriesBytes = seed.values.get("ordax.native.notifications.v1");
  const policyBytes = seed.values.get("ordax.native.notification-policy.v1");
  assert.ok(entriesBytes && policyBytes);

  const store = createNativeNotificationStore(deniedReadWindow(seed.values));
  store.load();
  store.loadPolicy();
  assert.equal(store.save([]), false);
  assert.equal(store.savePolicy({ doNotDisturb: false, disabledSources: [] }), false);
  assert.equal(seed.values.get("ordax.native.notifications.v1"), entriesBytes);
  assert.equal(seed.values.get("ordax.native.notification-policy.v1"), policyBytes);
});

test("unreadable personal owner partition blocks save for that owner only", () => {
  const device = { ownerKind: "device", ownerId: null };
  const state = (nextOrdinal) => ({
    ...createEmptyPersonalOrdaxStoreState(device),
    schema: PERSONAL_ORDAX_STORE_STATE_SCHEMA,
    nextOrdinal,
  });
  const seed = workingWindow();
  createNativePersonalOrdaxStore(seed).save(device, state(7));
  const [key, goodBytes] = [...seed.values.entries()][0];

  const store = createNativePersonalOrdaxStore(deniedReadWindow(seed.values));
  assert.throws(() => store.load(device), /unreadable/);
  // Blocked-owner save keeps this owner's existing fail-closed throw; the
  // runtime converts it to session persistence.
  assert.throws(() => store.save(device, state(1)), /requires recovery/);
  assert.equal(seed.values.get(key), goodBytes);
});

test("unreadable web workspace, preferences and memory records survive the next save", () => {
  const workspaceSeed = workingWindow();
  const workspace = createWebWorkspaceStore(workspaceSeed);
  const layout = { ...workspace.load(), activeAreaId: "area-2" };
  assert.equal(workspace.save(layout), true);
  const workspaceBytes = workspaceSeed.values.get("ordax.workspace.v2");
  const deniedWorkspace = createWebWorkspaceStore(deniedReadWindow(workspaceSeed.values));
  deniedWorkspace.load();
  assert.equal(deniedWorkspace.save(deniedWorkspace.load()), false);
  assert.equal(workspaceSeed.values.get("ordax.workspace.v2"), workspaceBytes);

  const preferenceSeed = workingWindow();
  createWebPreferenceStore(preferenceSeed).save({ "appearance.theme": "dark" });
  const preferenceBytes = preferenceSeed.values.get("ordax.preferences.v1");
  const deniedPreferences = createWebPreferenceStore(deniedReadWindow(preferenceSeed.values));
  deniedPreferences.load();
  assert.equal(deniedPreferences.save({ "regional.locale": "en-US" }), false);
  assert.equal(preferenceSeed.values.get("ordax.preferences.v1"), preferenceBytes);

  const memorySeed = workingWindow();
  const snapshot = { $schema: MEMORY_SNAPSHOT_SCHEMA, items: [] };
  assert.equal(createWebMemoryStore(memorySeed).save(snapshot), true);
  const memoryBytes = memorySeed.values.get("ordax.intelligence.memory.v1");
  const deniedMemory = createWebMemoryStore(deniedReadWindow(memorySeed.values));
  deniedMemory.load();
  assert.equal(deniedMemory.save(snapshot), false);
  assert.equal(memorySeed.values.get("ordax.intelligence.memory.v1"), memoryBytes);
});

test("unreadable sync state is not deleted or overwritten; checkpoint flush stays unconfirmed", async () => {
  const values = new Map([["ordax.sync-state.v1", "GOOD-QUEUE"]]);
  const syncState = createWebSyncStateStore(deniedReadWindow(values));
  assert.equal(syncState.load(), null);
  assert.equal(syncState.save(null), false);
  assert.equal(syncState.save("NEW"), false);
  assert.equal(values.get("ordax.sync-state.v1"), "GOOD-QUEUE");

  const checkpointValues = new Map();
  const seeded = createWebSyncCheckpointStore(workingWindow(checkpointValues));
  const checkpoint = { subjectId: "user-a", cursor: 3, revisions: {} };
  assert.equal(seeded.save(checkpoint), true);
  const checkpointBytes = checkpointValues.get("ordax.account-sync-checkpoint.v1");
  const denied = createWebSyncCheckpointStore(deniedReadWindow(checkpointValues));
  denied.load();
  assert.equal(denied.save(null), false);
  await assert.rejects(() => denied.flush(), /not confirmed/);
  assert.equal(checkpointValues.get("ordax.account-sync-checkpoint.v1"), checkpointBytes);
});

test("quota-full writes report failure and keep the previous record", () => {
  const values = new Map();
  const seeded = createNativeBrowserFavoritesStore(workingWindow(values));
  seeded.save(FAVORITE_STATE);
  const goodBytes = values.get(FAVORITES_KEY);

  const store = createNativeBrowserFavoritesStore(quotaWindow(values));
  assert.deepEqual(store.load(), FAVORITE_STATE);
  assert.equal(store.save({ nextOrdinal: 1, favorites: [] }), false);
  assert.equal(values.get(FAVORITES_KEY), goodBytes);
  // Session memory still reflects the attempted state; only durability failed.
  assert.deepEqual(store.load(), FAVORITE_STATE);
});
