import test from "node:test";
import assert from "node:assert/strict";

import { IDENTITY_SESSION_SCHEMA } from "../system/contracts/identity-session.mjs";
import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { SYNC_TRANSPORT_SCHEMA } from "../system/contracts/sync-transport.mjs";
import {
  WORKSPACE_STORE_SCHEMA,
  createDefaultWorkspaceRecord,
  validateWorkspaceRecord,
} from "../system/contracts/workspace-store.mjs";
import {
  createPreferenceSnapshot,
  setPreferenceValue,
} from "../system/services/preferences/catalog.mjs";
import { createPreferenceSyncRuntime } from "../system/services/sync/preference-runtime.mjs";
import { createWorkspaceMetadataBridge } from "../system/services/sync/workspace-metadata.mjs";
import { createAccountSyncRuntime } from "../system/services/sync/account-runtime.mjs";

// Offline-queue sweep trap: work queued while a flush pass is in flight
// must get another pass, and a transport failure must keep the pending
// mutation (same idempotency key) for exactly one later application.

function harness(applyMutation) {
  const identity = {
    schema: IDENTITY_SESSION_SCHEMA,
    getSnapshot: () => Object.freeze({
      state: "signed-in",
      subjectId: "user-1",
      displayName: "Pessoa",
    }),
    subscribe: () => () => {},
  };
  let snapshot = createPreferenceSnapshot();
  const listeners = new Set();
  const preferences = {
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => snapshot,
    set(id, value) {
      const next = setPreferenceValue(snapshot, id, value);
      if (next !== snapshot) {
        snapshot = next;
        for (const listener of [...listeners]) listener(snapshot);
      }
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
  };
  let workspace = createDefaultWorkspaceRecord();
  const bridge = createWorkspaceMetadataBridge({
    schema: WORKSPACE_STORE_SCHEMA,
    load: () => workspace,
    save(next) {
      workspace = validateWorkspaceRecord(next);
      return true;
    },
  });
  let ordinal = 0;
  const keys = (kind = "state") => `queue:${kind}:${++ordinal}:abcdefgh`;
  const transport = {
    schema: SYNC_TRANSPORT_SCHEMA,
    async snapshot() {
      return { cursor: 1, objects: [] };
    },
    async pullChanges({ afterCursor }) {
      return { afterCursor, nextCursor: afterCursor, changes: [] };
    },
    applyMutation,
  };
  const preferenceSync = createPreferenceSyncRuntime(preferences, {
    createIdempotencyKey: keys,
  });
  const sync = createAccountSyncRuntime({
    identitySession: identity,
    transport,
    preferenceSync,
    preferences,
    workspaceMetadataSource: bridge.source,
    workspaceStore: bridge.store,
    createIdempotencyKey: keys,
  });
  return { preferences, sync };
}

const ack = (value) => ({
  $schema: "prototype-ordax.sync-ack/1",
  objectId: value.objectId,
  dataClass: value.dataClass,
  serverRevision: value.baseServerRevision + 1,
  tombstone: false,
  applied: true,
  conflict: false,
});

const settle = () => new Promise((resolve) => setTimeout(resolve, 30));

test("mutation queued during an in-flight flush is applied without another trigger", async () => {
  const applied = [];
  let release = null;
  let hold = null;
  const { preferences, sync } = harness(async (value) => {
    applied.push(value.objectId);
    if (hold) await hold;
    return ack(value);
  });
  await sync.refresh();
  applied.length = 0;

  hold = new Promise((resolve) => { release = resolve; });
  preferences.set("accessibility.contrast", "high");
  await settle();
  assert.deepEqual(applied, ["preferences/surface"]);
  // Appearance queues while the preferences mutation is held in flight;
  // its flush request must not be dropped.
  preferences.set("appearance.theme", "dark");
  await settle();
  assert.equal(sync.getSnapshot().pendingMutationCount, 2);

  release();
  hold = null;
  await settle();
  assert.deepEqual(applied, ["preferences/surface", "appearance/theme"]);
  assert.equal(sync.getSnapshot().pendingMutationCount, 0);
  sync.destroy();
});

test("offline failure keeps pending visible and retry reuses the idempotency key once", async () => {
  const attempts = [];
  let online = true;
  const { preferences, sync } = harness(async (value) => {
    attempts.push([value.objectId, value.idempotencyKey]);
    if (!online) throw new Error("offline");
    return ack(value);
  });
  await sync.refresh();
  attempts.length = 0;

  online = false;
  preferences.set("accessibility.contrast", "high");
  await settle();
  assert.equal(attempts.length, 1, "offline queue must not hammer in a loop");
  assert.equal(sync.getSnapshot().pendingMutationCount, 1);

  online = true;
  await sync.flush();
  assert.equal(attempts.length, 2);
  assert.equal(attempts[1][1], attempts[0][1], "retry keeps the idempotency key");
  assert.equal(sync.getSnapshot().pendingMutationCount, 0);
  sync.destroy();
});
