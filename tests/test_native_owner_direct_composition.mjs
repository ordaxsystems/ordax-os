import assert from "node:assert/strict";
import test from "node:test";

import { IDENTITY_SESSION_SCHEMA } from "../system/contracts/identity-session.mjs";
import {
  SPACES_PORT_SCHEMA,
  SPACES_SNAPSHOT_SCHEMA,
} from "../system/contracts/spaces.mjs";
import {
  createOwnerIdentitySession,
  createOwnerLocalInstallPort,
  createOwnerSpacesCatalog,
  resolveOwnerDirectIdentity,
} from "../system/composition/native/owner-direct.mjs";

function windowWith({ session = null, storage = new Map() } = {}) {
  return {
    crypto: { randomUUID: () => "11111111-1111-4111-8111-111111111111" },
    localStorage: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
    },
    fetch: async () => (session === null
      ? { ok: false, status: 404, json: async () => ({}) }
      : { ok: true, status: 200, json: async () => session }),
  };
}

test("host key-hash subject enables owner-direct, never raw key", async () => {
  const identity = await resolveOwnerDirectIdentity(
    windowWith({ session: { productMode: "usb", ownerSubjectId: "owner-key-abc" } }),
  );
  assert.equal(identity.ownerDirect, true);
  assert.equal(identity.ownerSubjectId, "owner-key-abc");
  assert.equal(identity.source, "host-key-hash");
});

test("owner USB without host subject gets stable device-local subject", async () => {
  const storage = new Map();
  const first = await resolveOwnerDirectIdentity(
    windowWith({ session: { productMode: "usb" }, storage }),
  );
  const second = await resolveOwnerDirectIdentity(
    windowWith({ session: { productMode: "usb" }, storage }),
  );
  assert.equal(first.ownerDirect, true);
  assert.equal(first.ownerSubjectId, second.ownerSubjectId);
  assert.match(first.ownerSubjectId, /^owner-local-/);
});

test("native-disk mode is still the owner's machine: owner-direct on", async () => {
  const identity = await resolveOwnerDirectIdentity(
    windowWith({ session: { productMode: "native-disk" } }),
  );
  assert.equal(identity.ownerDirect, true);
  assert.match(identity.ownerSubjectId, /^owner-local-/);
  assert.equal(identity.source, "device-local");
});

test("host session failure never resurrects the account wall", async () => {
  const noSession = await resolveOwnerDirectIdentity(windowWith({}));
  assert.equal(noSession.ownerDirect, true);
  assert.match(noSession.ownerSubjectId, /^owner-local-/);
  const noFetch = await resolveOwnerDirectIdentity({
    crypto: { randomUUID: () => "22222222-2222-4222-8222-222222222222" },
    localStorage: { getItem: () => null, setItem: () => {} },
  });
  assert.equal(noFetch.ownerDirect, true);
  const noStorage = await resolveOwnerDirectIdentity({
    fetch: async () => { throw new Error("host down"); },
    localStorage: {
      getItem: () => { throw new Error("denied"); },
      setItem: () => { throw new Error("denied"); },
    },
  });
  assert.equal(noStorage.ownerDirect, true);
  assert.equal(noStorage.ownerSubjectId, "owner-local-device");
});

test("owner identity view: signed-out presents owner, account wins", () => {
  let snapshot = { state: "signed-out", subjectId: null, displayName: null };
  const listeners = new Set();
  const real = {
    schema: IDENTITY_SESSION_SCHEMA,
    getSnapshot: () => snapshot,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
  const view = createOwnerIdentitySession(real, "owner-local-1");
  assert.equal(view.getSnapshot().state, "signed-in");
  assert.equal(view.getSnapshot().subjectId, "owner-local-1");
  snapshot = { state: "signed-in", subjectId: "account-1", displayName: "Conta" };
  assert.equal(view.getSnapshot().subjectId, "account-1");
});

test("spaces catalog falls back to local personal space, account wins", async () => {
  let snapshot = { schema: SPACES_SNAPSHOT_SCHEMA, state: "unavailable", spaces: [] };
  const account = {
    schema: SPACES_PORT_SCHEMA,
    getSnapshot: () => snapshot,
    subscribe: () => () => {},
    refresh: async () => snapshot,
    reset() {},
    dispose() {},
  };
  const spaces = createOwnerSpacesCatalog(account, "owner-local-1");
  assert.equal(spaces.ownerLocalFallback, true);
  assert.equal(spaces.getSnapshot().state, "ready");
  assert.equal(spaces.getSnapshot().spaces[0].ownerId, "owner-local-1");
  snapshot = {
    schema: SPACES_SNAPSHOT_SCHEMA,
    state: "ready",
    spaces: [{
      schema: SPACES_PORT_SCHEMA,
      id: "account-space",
      name: "Conta",
      kind: "work",
      state: "active",
      ownerId: "account-1",
      profilePack: null,
    }],
  };
  assert.equal(spaces.ownerLocalFallback, false);
  assert.equal((await spaces.refresh()).spaces[0].id, "account-space");
});

test("owner local install port classifies and posts with warning", async () => {
  let posted = null;
  const port = createOwnerLocalInstallPort({
    fetch: async (url, options) => {
      posted = { url, body: JSON.parse(options.body) };
      return { ok: true, status: 200, json: async () => ({ state: "accepted" }) };
    },
  });
  const result = await port.install({
    appId: "demo",
    source: "checkout:system/apps/demo",
    kind: "local-path",
    warningAcknowledged: true,
  });
  assert.equal(result.state, "accepted");
  assert.equal(posted.url, "/__ordax/native/store-local-install");
  assert.equal(posted.body.verified, false);
  assert.equal(posted.body.warningAcknowledged, true);
  assert.match(posted.body.warning, /sem verificação/);
});

test("owner local install fails honestly without host endpoint", async () => {
  const port = createOwnerLocalInstallPort({
    fetch: async () => ({ ok: false, status: 404, json: async () => ({}) }),
  });
  await assert.rejects(
    port.install({ source: "/tmp/app", warningAcknowledged: true }),
    /HTTP 404/,
  );
});
