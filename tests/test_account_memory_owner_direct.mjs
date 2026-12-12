import assert from "node:assert/strict";
import test from "node:test";

import { IDENTITY_SESSION_SCHEMA } from "../system/contracts/identity-session.mjs";
import { SYNC_STATE_STORE_SCHEMA } from "../system/contracts/sync-state-store.mjs";
import { createMemoryRuntime } from "../system/services/memory/runtime.mjs";
import { createAccountMemorySyncAuthorization } from "../system/services/sync/account-memory-authorization.mjs";
import { createAccountMemoryEntitlementSession } from "../system/services/sync/account-memory-entitlement-session.mjs";
import { createAccountMemorySessionRuntime } from "../system/services/sync/account-memory-session-runtime.mjs";

const OWNER = "owner-key-subject";

function signedOut() {
  const snapshot = { state: "signed-out", subjectId: null, displayName: null };
  return {
    schema: IDENTITY_SESSION_SCHEMA,
    getSnapshot: () => snapshot,
    subscribe(listener) {
      listener(snapshot);
      return () => {};
    },
  };
}

test("owner-direct authorization needs no account and no entitlement server", async () => {
  const auth = createAccountMemorySyncAuthorization({
    identitySession: signedOut(),
    ownerDirect: true,
    ownerSubjectId: OWNER,
  });
  const snapshot = await auth.refresh();
  assert.equal(snapshot.state, "owner-direct");
  assert.equal(snapshot.decision, "allowed");
  assert.equal(snapshot.authority, "owner-key");
  assert.equal(auth.authorize({ subjectId: OWNER, dataClass: "memory" }), true);
  assert.equal(auth.authorize({ subjectId: "someone-else", dataClass: "memory" }), false);
  assert.equal(auth.authorize({ subjectId: OWNER, dataClass: "other" }), false);
  auth.destroy();
});

test("owner-direct requires a derived subject id, never implicit", () => {
  assert.throws(
    () => createAccountMemorySyncAuthorization({ identitySession: signedOut(), ownerDirect: true }),
    /ownerSubjectId/,
  );
});

test("entitlement session in owner-direct never queries a provider", async () => {
  const session = createAccountMemoryEntitlementSession({
    identitySession: signedOut(),
    ownerDirect: true,
    ownerSubjectId: OWNER,
  });
  assert.equal((await session.settled()).state, "owner-direct");
  assert.equal(session.authorize({ subjectId: OWNER, dataClass: "memory" }), true);
  session.destroy();
});

test("session runtime stages locally signed-out under the owner subject", () => {
  let payload = null;
  const runtime = createAccountMemorySessionRuntime({
    identitySession: signedOut(),
    memoryPort: createMemoryRuntime(),
    createSyncStateStore: () => ({
      schema: SYNC_STATE_STORE_SCHEMA,
      scope: "device",
      load: () => payload,
      save(value) { payload = value; return true; },
    }),
    authorizeSync: () => true,
    createIdempotencyKey: () => "owner-direct-key-1",
    ownerSubjectId: OWNER,
  });
  const result = runtime.stageUpsert({
    id: "11111111-1111-4111-8111-111111111111",
    ownerKind: "account",
    ownerId: OWNER,
    scope: "account",
    kind: "fact",
    sensitivity: "private",
    content: "owner local memory",
    provenance: "user-confirmed:owner-direct-test",
    sourceTimestamp: "2026-12-12T00:00:00Z",
    spaceId: null,
    projectId: null,
  });
  assert.notEqual(result.status, "blocked");
  assert.equal(runtime.getSnapshot().identityState, "owner-direct");
  assert.equal(runtime.pendingMutations().length, 1);
  runtime.destroy();
});
