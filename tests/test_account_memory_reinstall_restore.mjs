import assert from "node:assert/strict";
import test from "node:test";

import { IDENTITY_SESSION_SCHEMA } from "../system/contracts/identity-session.mjs";
import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";
import { SYNC_CHECKPOINT_STORE_SCHEMA } from "../system/contracts/sync-checkpoint-store.mjs";
import { SYNC_STATE_STORE_SCHEMA } from "../system/contracts/sync-state-store.mjs";
import { SYNC_TRANSPORT_SCHEMA } from "../system/contracts/sync-transport.mjs";
import {
  WORKSPACE_STORE_SCHEMA,
  createDefaultWorkspaceRecord,
  validateWorkspaceRecord,
} from "../system/contracts/workspace-store.mjs";
import { createMemoryRuntime } from "../system/services/memory/runtime.mjs";
import { createPreferenceSnapshot, setPreferenceValue } from "../system/services/preferences/catalog.mjs";
import { createAccountSyncRuntime } from "../system/services/sync/account-runtime.mjs";
import {
  createAccountMemorySyncRuntime,
  createMemorySyncObject,
  createMemorySyncTombstone,
} from "../system/services/sync/account-memory-runtime.mjs";
import { resolveMemorySyncConflict } from "../system/services/sync/memory-conflict-resolution.mjs";
import { createPreferenceSyncRuntime } from "../system/services/sync/preference-runtime.mjs";
import { createWorkspaceMetadataBridge } from "../system/services/sync/workspace-metadata.mjs";

const SUBJECT = "restore-user-1";

function signedInIdentity() {
  const snapshot = Object.freeze({ state: "signed-in", subjectId: SUBJECT, displayName: "Pessoa" });
  return {
    schema: IDENTITY_SESSION_SCHEMA,
    getSnapshot: () => snapshot,
    subscribe() {
      return () => {};
    },
  };
}

function preferencesRuntime() {
  let snapshot = createPreferenceSnapshot();
  const listeners = new Set();
  return {
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => snapshot,
    set(id, value) {
      const next = setPreferenceValue(snapshot, id, value);
      if (next === snapshot) return snapshot;
      snapshot = next;
      for (const listener of [...listeners]) listener(snapshot);
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      listener(snapshot);
      return () => listeners.delete(listener);
    },
  };
}

function workspaceStore() {
  let snapshot = createDefaultWorkspaceRecord();
  return {
    schema: WORKSPACE_STORE_SCHEMA,
    load: () => snapshot,
    save(next) {
      snapshot = validateWorkspaceRecord(next);
      return true;
    },
  };
}

function checkpointStore({ failFlush = false } = {}) {
  let staged = null;
  let durable = null;
  return {
    schema: SYNC_CHECKPOINT_STORE_SCHEMA,
    scope: "device",
    load: () => durable,
    save(next) {
      staged = next;
      return true;
    },
    async flush() {
      if (failFlush) throw new Error("checkpoint durability unavailable");
      durable = staged;
      return true;
    },
    peek: () => durable,
    staged: () => staged,
  };
}

function syncStateStore() {
  let value = null;
  return {
    schema: SYNC_STATE_STORE_SCHEMA,
    scope: "device",
    load: () => value,
    save(next) {
      value = next;
      return true;
    },
  };
}

function keyFactory(prefix) {
  let ordinal = 0;
  return (kind = "state") => `${prefix}:${kind}:${++ordinal}:abcdefgh`;
}

function remoteMemory() {
  return createMemorySyncObject({
    serverRevision: 9,
    item: {
      id: "restored-memory-1",
      ownerKind: "account",
      ownerId: SUBJECT,
      scope: "account",
      kind: "fact",
      sensitivity: "private",
      content: "memória autorizada restaurada após reinstalação simulada",
      provenance: "user-confirmed:reinstall-restore-proof",
      sourceTimestamp: "2026-09-29T20:20:00Z",
      spaceId: null,
      projectId: null,
    },
  });
}

function accountSnapshotObjects(memoryObject = remoteMemory()) {
  return [
    {
      objectId: "appearance/theme",
      dataClass: "appearance",
      objectSchemaVersion: 1,
      resolverVersion: 1,
      serverRevision: 4,
      tombstone: false,
      payload: { theme: "dark" },
    },
    {
      objectId: "preferences/surface",
      dataClass: "preferences",
      objectSchemaVersion: 1,
      resolverVersion: 1,
      serverRevision: 5,
      tombstone: false,
      payload: {
        "accessibility.contrast": "high",
        "accessibility.motion": "reduced",
        "accessibility.text-scale": "large",
      },
    },
    {
      objectId: "workspace/portable",
      dataClass: "workspace-metadata",
      objectSchemaVersion: 1,
      resolverVersion: 1,
      serverRevision: 7,
      tombstone: false,
      payload: {
        activeAreaId: "area-2",
        areas: [
          { id: "area-1", ordinal: 1, appIds: ["files"] },
          { id: "area-2", ordinal: 2, appIds: ["settings", "internet"] },
        ],
      },
    },
    memoryObject,
  ];
}

function createRestoreHarness(objects, { checkpoint = checkpointStore() } = {}) {
  const preferences = preferencesRuntime();
  const preferenceSync = createPreferenceSyncRuntime(preferences, {
    createIdempotencyKey: keyFactory("restore-preference"),
  });
  const bridge = createWorkspaceMetadataBridge(workspaceStore());
  const memory = createMemoryRuntime();
  const memorySync = createAccountMemorySyncRuntime({
    memoryPort: memory,
    subjectId: SUBJECT,
    syncStateStore: syncStateStore(),
    authorizeSync: () => true,
    createIdempotencyKey: keyFactory("restore-memory"),
  });
  const mutations = [];
  let snapshotCalls = 0;
  let pullCalls = 0;

  const transport = {
    schema: SYNC_TRANSPORT_SCHEMA,
    async snapshot() {
      snapshotCalls += 1;
      return Object.freeze({ cursor: 31, objects: Object.freeze(objects) });
    },
    async pullChanges({ afterCursor }) {
      pullCalls += 1;
      return Object.freeze({ afterCursor, nextCursor: afterCursor, changes: Object.freeze([]) });
    },
    async applyMutation(mutation) {
      mutations.push(mutation);
      throw new Error("fresh restore must not echo remote state as a local mutation");
    },
  };

  const accountSync = createAccountSyncRuntime({
    identitySession: signedInIdentity(),
    transport,
    checkpointStore: checkpoint,
    preferenceSync,
    preferences,
    workspaceMetadataSource: bridge.source,
    workspaceStore: bridge.store,
    memorySync,
    createIdempotencyKey: keyFactory("restore-account"),
  });

  return {
    preferences,
    preferenceSync,
    bridge,
    memory,
    memorySync,
    checkpoint,
    mutations,
    accountSync,
    counters: () => ({ snapshotCalls, pullCalls }),
    destroy() {
      accountSync.destroy();
      preferenceSync.destroy();
    },
  };
}

test("fresh install restores promoted account state and authorized Memory from one canonical snapshot without echo", async () => {
  const harness = createRestoreHarness(accountSnapshotObjects());
  const { preferences, bridge, memory, memorySync, checkpoint, mutations, accountSync } = harness;

  assert.equal(checkpoint.peek(), null, "simulated reinstall starts without a local account checkpoint");
  assert.deepEqual(memory.search({ ownerId: SUBJECT, scopes: ["account"] }), []);

  await accountSync.refresh();

  assert.deepEqual(harness.counters(), { snapshotCalls: 1, pullCalls: 0 });
  assert.equal(mutations.length, 0);
  assert.equal(checkpoint.peek().subjectId, SUBJECT);
  assert.equal(checkpoint.peek().cursor, 31);
  assert.equal(preferences.getSnapshot()["appearance.theme"], "dark");
  assert.equal(preferences.getSnapshot()["accessibility.contrast"], "high");
  assert.equal(preferences.getSnapshot()["accessibility.motion"], "reduced");
  assert.equal(preferences.getSnapshot()["accessibility.text-scale"], "large");
  assert.equal(bridge.source.getSnapshot().activeAreaId, "area-2");
  assert.deepEqual(bridge.source.getSnapshot().areas[1].appIds, ["settings", "internet"]);

  const restoredMemory = memory.search({ ownerId: SUBJECT, scopes: ["account"] });
  assert.equal(restoredMemory.length, 1);
  assert.equal(restoredMemory[0].id, "restored-memory-1");
  assert.equal(restoredMemory[0].content, "memória autorizada restaurada após reinstalação simulada");
  assert.equal(memorySync.getSnapshot().pendingMutationCount, 0);
  assert.equal(memorySync.getSnapshot().conflictCount, 0);
  assert.equal(memorySync.getSnapshot().reconciliationRequiredCount, 0);
  assert.equal(memorySync.getSnapshot().ownsCursor, false);
  assert.equal(memorySync.getSnapshot().ownsTransport, false);
  assert.equal(accountSync.getSnapshot().accountContinuity, "active");

  harness.destroy();
});

test("fresh install does not activate continuity when checkpoint durability cannot be confirmed", async () => {
  const checkpoint = checkpointStore({ failFlush: true });
  const harness = createRestoreHarness(accountSnapshotObjects(), { checkpoint });

  await harness.accountSync.refresh();

  assert.deepEqual(harness.counters(), { snapshotCalls: 1, pullCalls: 0 });
  assert.equal(checkpoint.peek(), null, "failed flush must never become a durable restore checkpoint");
  assert.equal(checkpoint.staged()?.cursor, 31, "the candidate checkpoint may be staged but is not durable");
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "not-active");
  assert.equal(harness.mutations.length, 0);

  harness.destroy();
});

test("fresh install rejects non-portable remote Memory and does not advance the account checkpoint", async () => {
  const valid = remoteMemory();
  const restricted = Object.freeze({
    ...valid,
    payload: Object.freeze({
      ...valid.payload,
      memory: Object.freeze({ ...valid.payload.memory, sensitivity: "restricted" }),
    }),
  });
  const harness = createRestoreHarness(accountSnapshotObjects(restricted));

  await harness.accountSync.refresh();

  assert.deepEqual(harness.counters(), { snapshotCalls: 1, pullCalls: 0 });
  assert.equal(harness.checkpoint.peek(), null, "unsafe snapshot must not become a durable restore checkpoint");
  assert.deepEqual(harness.memory.search({ ownerId: SUBJECT, scopes: ["account"] }), []);
  assert.equal(harness.memorySync.getSnapshot().pendingMutationCount, 0);
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "not-active");
  assert.equal(harness.mutations.length, 0);

  harness.destroy();
});

function createResyncHarness() {
  const preferences = preferencesRuntime();
  const preferenceSync = createPreferenceSyncRuntime(preferences, {
    createIdempotencyKey: keyFactory("resync-preference"),
  });
  const bridge = createWorkspaceMetadataBridge(workspaceStore());
  const memory = createMemoryRuntime();
  const memorySync = createAccountMemorySyncRuntime({
    memoryPort: memory,
    subjectId: SUBJECT,
    syncStateStore: syncStateStore(),
    authorizeSync: () => true,
    createIdempotencyKey: keyFactory("resync-memory"),
  });
  const checkpoint = checkpointStore();
  let snapshotObjects = accountSnapshotObjects().filter((object) => object.dataClass !== "memory");
  let snapshotCursor = 10;
  let snapshotCalls = 0;
  let pullCalls = 0;

  const transport = {
    schema: SYNC_TRANSPORT_SCHEMA,
    async snapshot() {
      snapshotCalls += 1;
      return Object.freeze({ cursor: snapshotCursor, objects: Object.freeze(snapshotObjects) });
    },
    async pullChanges({ afterCursor }) {
      pullCalls += 1;
      return Object.freeze({ afterCursor, nextCursor: afterCursor, changes: Object.freeze([]) });
    },
    async applyMutation() {
      throw new Error("resync scenario must not echo remote state as a local mutation");
    },
  };

  const accountSync = createAccountSyncRuntime({
    identitySession: signedInIdentity(),
    transport,
    checkpointStore: checkpoint,
    preferenceSync,
    preferences,
    workspaceMetadataSource: bridge.source,
    workspaceStore: bridge.store,
    memorySync,
    createIdempotencyKey: keyFactory("resync-account"),
  });

  return {
    memory,
    memorySync,
    checkpoint,
    accountSync,
    counters: () => ({ snapshotCalls, pullCalls }),
    setSnapshot(objects, cursor) {
      snapshotObjects = objects;
      snapshotCursor = cursor;
    },
    destroy() {
      accountSync.destroy();
      preferenceSync.destroy();
    },
  };
}

function localMemoryItem(id, content) {
  return {
    id,
    ownerKind: "account",
    ownerId: SUBJECT,
    scope: "account",
    kind: "fact",
    sensitivity: "private",
    content,
    provenance: "user-confirmed:resync-reconciliation-proof",
    sourceTimestamp: "2026-09-29T20:20:00Z",
    spaceId: null,
    projectId: null,
  };
}

async function stageConflictAndAcceptRemote(harness, id) {
  const item = localMemoryItem(id, "local intent that loses to the remote");
  harness.memory.remember(item);
  const staged = harness.memorySync.stageUpsert(item);
  assert.equal(staged.status, "pending");
  const conflictTransport = {
    schema: SYNC_TRANSPORT_SCHEMA,
    async snapshot() { throw new Error("unused"); },
    async pullChanges() { throw new Error("unused"); },
    async applyMutation(mutation) {
      return Object.freeze({
        objectId: mutation.objectId,
        dataClass: "memory",
        serverRevision: 6,
        conflict: true,
      });
    },
  };
  await harness.memorySync.flush(conflictTransport);
  assert.equal(harness.memorySync.getSnapshot().conflictCount, 1);
  const resolution = resolveMemorySyncConflict({
    conflict: harness.memorySync.pendingConflicts()[0],
    pendingMutation: harness.memorySync.pendingMutations()[0],
    decision: "accept-authoritative-remote",
    subjectId: SUBJECT,
    createIdempotencyKey: keyFactory("resync-resolution"),
  });
  const applied = harness.memorySync.applyConflictResolution(resolution);
  assert.equal(applied.status, "reconciliation-required");
  assert.equal(harness.memorySync.getSnapshot().reconciliationRequiredCount, 1);
}

test("accept-remote Memory reconciliation completes through a canonical snapshot resync once the checkpoint exists", async () => {
  const harness = createResyncHarness();

  await harness.accountSync.refresh();
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "active");
  assert.equal(harness.checkpoint.peek().cursor, 10);
  assert.deepEqual(harness.counters(), { snapshotCalls: 1, pullCalls: 0 });

  await stageConflictAndAcceptRemote(harness, "restored-memory-1");

  // The pull stream has no new change for the accepted object: its change is
  // already behind the persisted checkpoint. Only the canonical snapshot can
  // re-deliver it, at the same revision the owner accepted.
  const authoritative = createMemorySyncObject({
    item: localMemoryItem("restored-memory-1", "authoritative remote content restored by resync"),
    serverRevision: 6,
  });
  harness.setSnapshot(
    [...accountSnapshotObjects().filter((object) => object.dataClass !== "memory"), authoritative],
    11,
  );

  await harness.accountSync.refresh();

  assert.equal(harness.counters().snapshotCalls, 2, "reconciliation must re-fetch the canonical snapshot");
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "active");
  assert.equal(harness.memorySync.getSnapshot().conflictCount, 0);
  assert.equal(harness.memorySync.getSnapshot().reconciliationRequiredCount, 0);
  assert.equal(harness.memorySync.getSnapshot().pendingMutationCount, 0);
  assert.deepEqual(
    harness.memory.search({ ownerId: SUBJECT, scopes: ["account"] }).map((entry) => entry.content),
    ["authoritative remote content restored by resync"],
  );
  assert.equal(harness.checkpoint.peek().cursor, 11);

  harness.destroy();
});

test("accept-remote Memory reconciliation restores an authoritative tombstone through the resync", async () => {
  const harness = createResyncHarness();

  await harness.accountSync.refresh();
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "active");

  await stageConflictAndAcceptRemote(harness, "restored-memory-1");
  assert.equal(harness.memory.search({ ownerId: SUBJECT, scopes: ["account"] }).length, 1);

  const tombstone = createMemorySyncTombstone({ id: "restored-memory-1", ownerId: SUBJECT, serverRevision: 6 });
  harness.setSnapshot(
    [...accountSnapshotObjects().filter((object) => object.dataClass !== "memory"), tombstone],
    11,
  );

  await harness.accountSync.refresh();

  assert.equal(harness.counters().snapshotCalls, 2);
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "active");
  assert.equal(harness.memorySync.getSnapshot().conflictCount, 0);
  assert.deepEqual(harness.memory.search({ ownerId: SUBJECT, scopes: ["account"] }), []);

  harness.destroy();
});

test("ordinary refresh with a loaded checkpoint and no outstanding reconciliation keeps using the pull stream", async () => {
  const harness = createRestoreHarness(accountSnapshotObjects());

  await harness.accountSync.refresh();
  await harness.accountSync.refresh();

  assert.deepEqual(harness.counters(), { snapshotCalls: 1, pullCalls: 1 });
  assert.equal(harness.accountSync.getSnapshot().accountContinuity, "active");

  harness.destroy();
});
