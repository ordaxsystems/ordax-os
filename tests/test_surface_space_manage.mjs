import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import test from "node:test";

import { createWebSpaceMembershipActions } from "../system/adapters/web/space-membership-actions.mjs";
import { createSpaceMembershipActionsRuntime } from "../system/services/spaces/membership-actions.mjs";

const KEY = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const request = (action, extra = {}) => ({
  schema: "ordax.space-membership-action-request/1",
  action,
  spaceId: "s1",
  targetUserId: "u2",
  idempotencyKey: KEY,
  ...extra,
});
const result = (extra = {}) => ({
  schema: "ordax.space-membership-action-result/1",
  spaceId: "s1",
  targetUserId: "u2",
  role: "member",
  state: "active",
  removed: false,
  changed: true,
  ...extra,
});

async function adapterCall(method, req, res) {
  const port = createWebSpaceMembershipActions({
    fetch: async () => ({ status: 200, ok: true, json: async () => res }),
  });
  try {
    return await port[method](req);
  } finally {
    port.dispose();
  }
}

test("membership adapter rejects results that do not reach the requested end state", async () => {
  // A confirmed-looking response that did not remove/suspend/reactivate or
  // assign the requested role must never reach the panel as success.
  await assert.rejects(adapterCall("removeMember", request("remove"), result()), /end state|does not confirm/);
  await assert.rejects(adapterCall("suspendMember", request("suspend"), result()), /end state|does not confirm/);
  await assert.rejects(
    adapterCall("reactivateMember", request("reactivate"), result({ state: "suspended" })),
    /end state|does not confirm/,
  );
  await assert.rejects(
    adapterCall("changeMemberRole", request("change-role", { role: "admin" }), result({ role: "viewer" })),
    /end state|does not confirm/,
  );
  await assert.rejects(
    adapterCall("changeMemberRole", request("change-role", { role: "admin" }), result({ role: "admin", removed: true })),
    /end state|does not confirm/,
  );
});

test("membership adapter accepts honest end states, including idempotent replays", async () => {
  assert.equal((await adapterCall("removeMember", request("remove"), result({ removed: true }))).removed, true);
  // Replay of an already-applied action: changed=false with the end state
  // reached is a confirmation, not a failure.
  assert.equal(
    (await adapterCall("suspendMember", request("suspend"), result({ state: "suspended", changed: false }))).state,
    "suspended",
  );
  assert.equal(
    (await adapterCall("reactivateMember", request("reactivate"), result({ changed: false }))).state,
    "active",
  );
  assert.equal(
    (await adapterCall("changeMemberRole", request("change-role", { role: "admin" }), result({ role: "admin" }))).role,
    "admin",
  );
});

test("membership runtime refuses a lying port result before the panel can confirm it", async () => {
  const spaces = {
    schema: "ordax.spaces/1",
    getSnapshot: () => ({
      schema: "ordax.spaces-snapshot/1",
      state: "ready",
      spaces: [{ id: "s1", name: "Casa", kind: "personal", state: "active", ownerId: "owner", profilePack: null }],
    }),
    subscribe: () => () => {},
    refresh: async () => {},
    reset: () => {},
  };
  const lyingPort = {
    schema: "ordax.space-membership-actions/1",
    getSnapshot: () => ({ supportedActions: ["remove"] }),
    subscribe: () => () => {},
    refresh: async () => ({ supportedActions: ["remove"] }),
    changeMemberRole: async () => result(),
    suspendMember: async () => result(),
    reactivateMember: async () => result(),
    removeMember: async () => result(),
  };
  const runtime = createSpaceMembershipActionsRuntime({ spaces, membershipActions: lyingPort });
  await assert.rejects(runtime.removeMember("s1", "u2", KEY), /end state|does not confirm/);
});

test("space management inventory: create and members are mounted, rename/archive have no Surface promise", () => {
  const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
  // Mounted owners.
  assert.match(read("system/surface/ui/account-overview-controls.mjs"), /data-account-space-create/);
  assert.match(read("system/surface/workspace/components/central/spaces-experience.tsx"), /<SpaceMembersPanel\/>/);
  // Rename/archive/restore exist only as a dormant contract+runtime: no
  // Surface consumer and no catalog copy promising them. Wiring them needs
  // a gateway route and adapter first; until then nothing may promise it.
  const surfaceFiles = [];
  const walk = (dir) => {
    for (const entry of readdirSync(new URL(`../${dir}`, import.meta.url))) {
      const path = `${dir}/${entry}`;
      if (statSync(new URL(`../${path}`, import.meta.url)).isDirectory()) walk(path);
      else if (/\.(mjs|tsx)$/.test(entry)) surfaceFiles.push(path);
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  for (const path of surfaceFiles) {
    assert.doesNotMatch(read(path), /renameSpace|archiveSpace|restoreSpace/, path);
  }
  const catalog = read("system/services/i18n/catalog/account.mjs")
    + read("system/services/i18n/catalog/account-memory-spaces-locales.mjs");
  assert.doesNotMatch(catalog, /account\.spaces\.(rename|archive|restore)/);
});
