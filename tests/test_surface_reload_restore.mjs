import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { createNativeWorkspaceStore } from "../system/adapters/native/workspace.mjs";
import { validateWorkspaceRecord } from "../system/contracts/workspace-store.mjs";
import {
  createSurfaceState,
  createWorkspaceSnapshot,
  getActiveArea,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";

function recordWith(appId) {
  return validateWorkspaceRecord({
    activeAreaId: "area-1",
    nextAreaOrdinal: 3,
    areas: [
      {
        id: "area-1",
        ordinal: 1,
        windows: [{
          id: appId,
          appId,
          minimized: false,
          maximized: true,
          placementOrdinal: 1,
          positionX: null,
          positionY: null,
          target: null,
        }],
        activeWindowId: appId,
        nextWindowOrdinal: 2,
      },
      { id: "area-2", ordinal: 2, windows: [], activeWindowId: null, nextWindowOrdinal: 1 },
    ],
  });
}

function stateWith(appId) {
  return createSurfaceState(
    { capabilityIds: [], connectivity: "online" },
    {},
    recordWith(appId),
  );
}

test("workspace.restore adopts the new owner's record wholesale", () => {
  let state = stateWith("account");
  state = reduceSurfaceState(state, { type: "launcher.toggle" });
  assert.equal(state.launcherOpen, true);
  const preferences = state.preferences;
  const restored = reduceSurfaceState(state, {
    type: "workspace.restore",
    record: recordWith("settings"),
  });
  assert.deepEqual(getActiveArea(restored).windows.map((w) => w.id), ["settings"]);
  assert.equal(getActiveArea(restored).activeWindowId, "settings");
  assert.equal(restored.launcherOpen, false);
  // Preferences and presentation are not workspace-record state.
  assert.equal(restored.preferences, preferences);
  assert.equal(restored.presentation, state.presentation);
  // The snapshot saved after adoption is the new owner's, never the old one.
  assert.deepEqual(
    createWorkspaceSnapshot(restored).areas[0].windows.map((w) => w.id),
    ["settings"],
  );
});

test("workspace.restore rejects an invalid record instead of adopting it", () => {
  const state = stateWith("account");
  assert.throws(
    () => reduceSurfaceState(state, { type: "workspace.restore", record: { areas: "no" } }),
    TypeError,
  );
});

test("owner switch without reload never saves the previous owner's windows", () => {
  const values = new Map();
  const store = createNativeWorkspaceStore({
    localStorage: {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => values.set(key, String(value)),
    },
  });
  const subject = (id) => ({ state: "signed-in", subjectId: id, displayName: id });
  store.selectOwner(subject("A"));
  assert.equal(store.save(recordWith("account")), true);
  store.selectOwner(subject("B"));
  assert.equal(store.save(recordWith("settings")), true);

  // Mounted as A, then the verified owner changes to B without a reload:
  // adoption loads B's record, and the next save (persist action or
  // destroy) writes B's windows back into B's partition.
  store.selectOwner(subject("A"));
  let state = createSurfaceState(
    { capabilityIds: [], connectivity: "online" },
    {},
    store.load(),
  );
  assert.deepEqual(getActiveArea(state).windows.map((w) => w.id), ["account"]);
  assert.equal(store.selectOwner(subject("B")), true);
  state = reduceSurfaceState(state, { type: "workspace.restore", record: store.load() });
  assert.deepEqual(getActiveArea(state).windows.map((w) => w.id), ["settings"]);
  assert.equal(store.save(createWorkspaceSnapshot(state)), true);
  assert.deepEqual(store.load().areas[0].windows.map((w) => w.id), ["settings"]);
  store.selectOwner(subject("A"));
  assert.deepEqual(store.load().areas[0].windows.map((w) => w.id), ["account"]);
});

test("composition adopts on owner change and adoption never persists first", () => {
  const composition = readFileSync(
    new URL("../system/composition/native/main.mjs", import.meta.url),
    "utf8",
  );
  assert.match(composition, /selectOwner\(snapshot\)\) surface\.reloadWorkspace\(\)/);
  const surface = readFileSync(
    new URL("../system/surface/ui/surface.mjs", import.meta.url),
    "utf8",
  );
  assert.match(surface, /reloadWorkspace\(\) \{/);
  assert.match(surface, /dispatch\(\{ type: "workspace\.restore", record: workspacePort\.load\(\) \}\)/);
  const persistActions = surface.match(/WORKSPACE_PERSIST_ACTIONS = new Set\(\[([\s\S]*?)\]\)/)[1];
  assert.doesNotMatch(persistActions, /workspace\.restore/);
});

test("store toast re-arms its dismissal after a back-forward cache restore", () => {
  const app = readFileSync(
    new URL("../system/surface/workspace/components/store/presentation/app.js", import.meta.url),
    "utf8",
  );
  // The toast queue owns dismissal: pagehide pauses it (keeping the
  // remaining time) and pageshow resumes it, so a back-forward cache
  // restore re-arms dismissal instead of leaving the toast on screen.
  assert.match(app, /listen\(viewWindow,'pagehide',\(\)=>\{[^}]*toastQueue\.pause\(\);\}\);/);
  assert.match(app, /listen\(viewWindow,'pageshow',\(\)=>\{startQueue\(\);toastQueue\.resume\(\);\}\);/);
});
