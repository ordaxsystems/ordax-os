import test from "node:test";
import assert from "node:assert/strict";
import { presentationDestination } from "../system/surface/workspace/presentation.mjs";
import { syncDesktopPresentationToggle } from "../system/surface/ui/desktop-shell.mjs";

import { createNativeWorkspaceStore } from "../system/adapters/native/workspace.mjs";
import { createWebWorkspaceStore } from "../system/adapters/web/workspace.mjs";
import {
  MAX_WORKSPACE_AREAS,
  MAX_WORKSPACE_COORDINATE,
  MAX_WORKSPACE_WINDOWS,
  migrateLegacyWorkspaceRecord,
  validateWorkspaceRecord,
} from "../system/contracts/workspace-store.mjs";
import {
  WORKSPACE_METADATA_SCHEMA,
  validateWorkspaceMetadata,
} from "../system/contracts/workspace-metadata-source.mjs";
import {
  createSurfaceState,
  createWorkspaceSnapshot,
  getActiveArea,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";
import { createAppRuntimeCatalog } from "../system/apps/runtime-catalog.mjs";

function baseline(workspaceSeed = null) {
  return createSurfaceState(
    { capabilityIds: [], connectivity: "online" },
    {},
    workspaceSeed,
  );
}

function createMemoryStorage() {
  const values = new Map();
  return {
    getItem(key) {
      return values.has(key) ? values.get(key) : null;
    },
    setItem(key, value) {
      values.set(key, String(value));
    },
    removeItem(key) {
      values.delete(key);
    },
    raw(key) {
      return values.get(key);
    },
  };
}

function active(state) {
  return getActiveArea(state);
}

function legacyWithAccount() {
  return {
    windows: [{
      id: "account",
      appId: "account",
      minimized: false,
      maximized: false,
      placementOrdinal: 1,
      positionX: 144,
      positionY: 96,
    }],
    activeWindowId: "account",
    nextWindowOrdinal: 2,
  };
}

test("default workspace starts with two real independent areas", () => {
  const state = baseline();
  assert.deepEqual(state.areas.map((area) => area.id), ["area-1", "area-2"]);
  assert.deepEqual(state.areas.map((area) => area.ordinal), [1, 2]);
  assert.equal(state.activeAreaId, "area-1");
  assert.equal(state.nextAreaOrdinal, 3);
  assert.equal(active(state).windows.length, 0);
});

test("launched windows receive stable placement ordinals and start maximized", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });

  assert.equal(active(state).windows.length, 2);
  assert.equal(active(state).windows[0].placementOrdinal, 1);
  assert.equal(active(state).windows[1].placementOrdinal, 2);
  assert.equal(active(state).windows[0].maximized, true);
  assert.equal(active(state).windows[1].maximized, true);
  assert.equal(state.areas[1].windows.length, 0);
});

test("focusing an already-active top window is a no-op", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  const focused = state;
  state = reduceSurfaceState(state, { type: "window.focus", windowId: "account" });
  assert.equal(state, focused);
});

test("area switching preserves independent window sets and focus", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  state = reduceSurfaceState(state, { type: "window.move", windowId: "account", x: 123.4, y: 87.6 });
  const firstArea = active(state);
  assert.equal(firstArea.windows[0].positionX, 123);
  assert.equal(firstArea.windows[0].positionY, 88);

  state = reduceSurfaceState(state, { type: "area.switch", areaId: "area-2" });
  assert.equal(active(state).windows.length, 0);
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });
  assert.deepEqual(active(state).windows.map((item) => item.id), ["settings"]);

  state = reduceSurfaceState(state, { type: "area.switch", areaId: "area-1" });
  assert.deepEqual(active(state).windows.map((item) => item.id), ["account"]);
  assert.equal(active(state).windows[0].positionX, 123);
  assert.equal(active(state).activeWindowId, "account");
});

test("same singleton window id in separate areas proves identity is area-scoped", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "area.switch", areaId: "area-2" });
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });

  const first = state.areas[0];
  const second = state.areas[1];
  assert.notEqual(first.id, second.id);
  assert.equal(first.windows[0].id, "account");
  assert.equal(second.windows[0].id, "account");
  assert.equal(first.windows[0].appId, second.windows[0].appId);
  assert.notDeepEqual(
    [first.id, first.windows[0].id],
    [second.id, second.windows[0].id],
  );
});

test("sync workspace metadata does not surface window-private extras", () => {
  const snapshot = validateWorkspaceMetadata({
    $schema: WORKSPACE_METADATA_SCHEMA,
    activeAreaId: "area-1",
    secret: "must-not-survive",
    areas: [{
      id: "area-1",
      ordinal: 1,
      appIds: ["account"],
      activeWindowId: "account",
      target: "/private/path",
      windows: [{ id: "account", target: "/private/path" }],
    }],
  });

  assert.deepEqual(Object.keys(snapshot).sort(), ["$schema", "activeAreaId", "areas"].sort());
  assert.deepEqual(Object.keys(snapshot.areas[0]).sort(), ["appIds", "id", "ordinal"].sort());
  assert.equal("target" in snapshot.areas[0], false);
  assert.equal("activeWindowId" in snapshot.areas[0], false);
  assert.equal("windows" in snapshot.areas[0], false);
  assert.equal("secret" in snapshot, false);
});

test("app navigation targets are isolated per area and survive snapshot recovery", () => {
  let state = baseline();
  state = reduceSurfaceState(state, {
    type: "app.launch",
    appId: "system",
    target: "updates",
  });
  assert.equal(active(state).windows[0].target, "updates");

  state = reduceSurfaceState(state, { type: "area.switch", areaId: "area-2" });
  state = reduceSurfaceState(state, {
    type: "app.launch",
    appId: "system",
    target: "about",
  });
  assert.equal(active(state).windows[0].target, "about");

  const recovered = baseline(createWorkspaceSnapshot(state));
  assert.equal(recovered.activeAreaId, "area-2");
  assert.equal(recovered.areas[0].windows[0].target, "updates");
  assert.equal(recovered.areas[1].windows[0].target, "about");

  const firstArea = reduceSurfaceState(recovered, {
    type: "area.switch",
    areaId: "area-1",
  });
  assert.equal(active(firstArea).windows[0].target, "updates");
});

test("app target updates preserve window lifecycle and survive snapshot recovery", () => {
  let state = baseline();
  state = reduceSurfaceState(state, {
    type: "app.launch",
    appId: "account",
    target: "/Documentos",
  });
  const before = state;
  const beforeWindow = active(state).windows[0];
  state = reduceSurfaceState(state, {
    type: "app.target",
    appId: "account",
    target: "/Downloads",
  });

  assert.equal(active(state).windows[0].target, "/Downloads");
  assert.equal(active(state).activeWindowId, active(before).activeWindowId);
  assert.equal(active(state).windows[0].minimized, beforeWindow.minimized);
  assert.equal(active(state).windows[0].maximized, beforeWindow.maximized);
  assert.equal(active(state).windows[0].placementOrdinal, beforeWindow.placementOrdinal);

  const recovered = baseline(createWorkspaceSnapshot(state));
  assert.equal(recovered.areas[0].windows[0].target, "/Downloads");

  const unchanged = reduceSurfaceState(state, {
    type: "app.target",
    appId: "account",
    target: "/Downloads",
  });
  assert.equal(unchanged, state);
});

test("launch without a target preserves an existing singleton target", () => {
  let state = baseline();
  state = reduceSurfaceState(state, {
    type: "app.launch",
    appId: "settings",
    target: "network",
  });
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });
  assert.equal(active(state).windows[0].target, "network");

  state = reduceSurfaceState(state, {
    type: "app.launch",
    appId: "settings",
    target: "appearance",
  });
  assert.equal(active(state).windows[0].target, "appearance");
});

test("workspace target validation is bounded and rejects control characters", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  assert.throws(
    () => reduceSurfaceState(state, {
      type: "app.target",
      appId: "account",
      target: "bad\ntarget",
    }),
    TypeError,
  );
  assert.throws(
    () => reduceSurfaceState(state, {
      type: "app.launch",
      appId: "system",
      target: "bad\ntarget",
    }),
    TypeError,
  );
  assert.throws(
    () => reduceSurfaceState(state, {
      type: "app.launch",
      appId: "system",
      target: "x".repeat(4097),
    }),
    TypeError,
  );
});

test("new areas get monotonic identities and become active", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "area.create" });
  assert.equal(state.activeAreaId, "area-3");
  assert.equal(state.nextAreaOrdinal, 4);
  assert.deepEqual(state.areas.map((area) => area.ordinal), [1, 2, 3]);
  assert.equal(active(state).windows.length, 0);
});

test("area creation is bounded", () => {
  let state = baseline();
  while (state.areas.length < MAX_WORKSPACE_AREAS) {
    state = reduceSurfaceState(state, { type: "area.create" });
  }
  const saturated = state;
  state = reduceSurfaceState(state, { type: "area.create" });
  assert.equal(state, saturated);
  assert.equal(state.areas.length, MAX_WORKSPACE_AREAS);
});

test("maximized windows reject movement and preserve restored geometry", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  assert.equal(active(state).windows[0].maximized, true);

  const initialMaximized = state;
  state = reduceSurfaceState(state, { type: "window.move", windowId: "account", x: 300, y: 200 });
  assert.equal(state, initialMaximized);

  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  assert.equal(active(state).windows[0].maximized, false);
  state = reduceSurfaceState(state, { type: "window.move", windowId: "account", x: 80, y: 64 });
  assert.equal(active(state).windows[0].positionX, 80);
  assert.equal(active(state).windows[0].positionY, 64);

  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  const maximizedState = state;
  state = reduceSurfaceState(state, { type: "window.move", windowId: "account", x: 300, y: 200 });
  assert.equal(state, maximizedState);

  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  assert.equal(active(state).windows[0].positionX, 80);
  assert.equal(active(state).windows[0].positionY, 64);
});

test("invalid window coordinates fail closed", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  assert.throws(
    () => reduceSurfaceState(state, { type: "window.move", windowId: "account", x: -1, y: 10 }),
    TypeError,
  );
  assert.throws(
    () => reduceSurfaceState(state, { type: "window.move", windowId: "account", x: Number.NaN, y: 10 }),
    TypeError,
  );
});

test("workspace snapshot round-trips all areas and active area", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  state = reduceSurfaceState(state, { type: "window.move", windowId: "account", x: 144, y: 96 });
  state = reduceSurfaceState(state, { type: "area.switch", areaId: "area-2" });
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });

  const snapshot = createWorkspaceSnapshot(state);
  const recovered = baseline(snapshot);
  assert.equal(recovered.activeAreaId, "area-2");
  assert.equal(recovered.areas[0].windows[0].positionX, 144);
  assert.equal(recovered.areas[0].windows[0].positionY, 96);
  assert.equal(recovered.areas[1].windows[0].maximized, true);
  assert.equal(active(recovered).activeWindowId, "settings");
  assert.equal(recovered.launcherOpen, false);
});

test("workspace recovery drops unknown apps independently per area", () => {
  const persisted = validateWorkspaceRecord({
    activeAreaId: "area-1",
    nextAreaOrdinal: 3,
    areas: [
      {
        id: "area-1",
        ordinal: 1,
        windows: [
          {
            id: "account",
            appId: "account",
            minimized: false,
            maximized: false,
            placementOrdinal: 1,
            positionX: null,
            positionY: null,
          },
          {
            id: "ghost",
            appId: "ghost",
            minimized: false,
            maximized: false,
            placementOrdinal: 2,
            positionX: null,
            positionY: null,
          },
        ],
        activeWindowId: "ghost",
        nextWindowOrdinal: 3,
      },
      {
        id: "area-2",
        ordinal: 2,
        windows: [],
        activeWindowId: null,
        nextWindowOrdinal: 1,
      },
    ],
  });

  const recovered = baseline(persisted);
  assert.deepEqual(recovered.areas[0].windows.map((item) => item.id), ["account"]);
  assert.equal(recovered.areas[0].activeWindowId, "account");
  assert.equal(recovered.areas[0].nextWindowOrdinal, 3);
});

test("workspace contract rejects malformed area references and unbounded coordinates", () => {
  assert.throws(
    () => validateWorkspaceRecord({ activeAreaId: "area-9", nextAreaOrdinal: 3, areas: [] }),
    TypeError,
  );
  assert.throws(
    () => validateWorkspaceRecord({
      activeAreaId: "area-1",
      nextAreaOrdinal: 3,
      areas: [{
        id: "area-1",
        ordinal: 1,
        windows: [{
          id: "account",
          appId: "account",
          minimized: false,
          maximized: false,
          placementOrdinal: 1,
          positionX: 1_000_001,
          positionY: 0,
        }],
        activeWindowId: "account",
        nextWindowOrdinal: 2,
      }],
    }),
    TypeError,
  );
});

test("legacy v1 record migrates into Area 01 without losing layout", () => {
  const migrated = migrateLegacyWorkspaceRecord(legacyWithAccount());
  assert.equal(migrated.activeAreaId, "area-1");
  assert.equal(migrated.areas.length, 2);
  assert.equal(migrated.areas[0].windows[0].id, "account");
  assert.equal(migrated.areas[0].windows[0].positionX, 144);
  assert.equal(migrated.areas[1].windows.length, 0);
  assert.equal(migrated.nextAreaOrdinal, 3);
});

test("Web adapter migrates v1 only when v2 is absent", () => {
  const storage = createMemoryStorage();
  storage.setItem("ordax.workspace.v1", JSON.stringify(legacyWithAccount()));
  const store = createWebWorkspaceStore({ localStorage: storage });
  const loaded = store.load();
  assert.equal(loaded.areas[0].windows[0].id, "account");
  assert.equal(typeof storage.raw("ordax.workspace.v2"), "string");
  assert.equal(storage.raw("ordax.workspace.v1"), undefined, "Migrated v1 must not remain a second stored Workspace");

  storage.setItem("ordax.workspace.v2", "{broken");
  const recovered = createWebWorkspaceStore({ localStorage: storage }).load();
  assert.equal(recovered.areas[0].windows.length, 0);
});

test("Web Workspace retires stale v1 only after valid v2 and never revives corrupted v2", () => {
  const storage = createMemoryStorage();
  const canonical = validateWorkspaceRecord(null);
  storage.setItem("ordax.workspace.v2", JSON.stringify(canonical));
  storage.setItem("ordax.workspace.v1", JSON.stringify(legacyWithAccount()));
  assert.deepEqual(createWebWorkspaceStore({ localStorage: storage }).load(), canonical);
  assert.equal(storage.raw("ordax.workspace.v1"), undefined);
  storage.setItem("ordax.workspace.v2", "{corrupted");
  storage.setItem("ordax.workspace.v1", JSON.stringify(legacyWithAccount()));
  const failed = createWebWorkspaceStore({ localStorage: storage }).load();
  assert.equal(failed.areas[0].windows.length, 0, "Corrupt current v2 may not restore a stale v1");
  assert.equal(typeof storage.raw("ordax.workspace.v1"), "string",
    "Do not destroy older data when the current v2 is corrupt");
});

test("Web Workspace preserves validated migrated layout when a v2 write is denied", () => {
  const storage = createMemoryStorage();
  storage.setItem("ordax.workspace.v1", JSON.stringify(legacyWithAccount()));
  let denyWrite = true;
  const windowRef = { localStorage: {
    getItem: key => storage.getItem(key),
    setItem(key, value) {
      if (denyWrite) throw new Error("quota");
      storage.setItem(key, value);
    },
    removeItem: key => storage.removeItem(key),
  } };
  const store = createWebWorkspaceStore(windowRef);
  const recovered = store.load();
  assert.equal(recovered.areas[0].windows[0].id, "account",
    "A temporary storage failure must not discard a valid migrated layout");
  assert.equal(storage.raw("ordax.workspace.v2"), undefined);
  assert.equal(typeof storage.raw("ordax.workspace.v1"), "string");
  denyWrite = false;
  assert.equal(store.save(recovered), true);
  assert.equal(typeof storage.raw("ordax.workspace.v2"), "string");
  assert.equal(storage.raw("ordax.workspace.v1"), undefined);
});

test("Web Workspace cleanup failure does not roll back a committed v2", () => {
  const storage = createMemoryStorage();
  storage.setItem("ordax.workspace.v1", JSON.stringify(legacyWithAccount()));
  const windowRef = { localStorage: {
    getItem: key => storage.getItem(key),
    setItem: (key, value) => storage.setItem(key, value),
    removeItem() { throw new Error("cleanup denied"); },
  } };
  const store = createWebWorkspaceStore(windowRef);
  assert.equal(store.load().areas[0].windows[0].id, "account");
  assert.equal(typeof storage.raw("ordax.workspace.v2"), "string");
  assert.equal(typeof storage.raw("ordax.workspace.v1"), "string");
  assert.equal(store.save(validateWorkspaceRecord(null)), true);
  assert.equal(createWebWorkspaceStore(windowRef).load().areas[0].windows.length, 0,
    "v2 remains the single source of truth when best-effort cleanup fails");
});

test("Web Workspace revocation of browser storage keeps last validated session layout", () => {
  const storage = createMemoryStorage();
  const store = createWebWorkspaceStore({ localStorage: {
    getItem(key) {
      if (storage.revoked) throw new Error("SecurityError");
      return storage.getItem(key);
    },
    setItem: (key, value) => storage.setItem(key, value),
    removeItem: key => storage.removeItem(key),
  } });
  const canonical = validateWorkspaceRecord(null);
  assert.equal(store.save(canonical), true);
  storage.revoked = true;
  assert.deepEqual(store.load(), canonical);
});

test("Native adapter quarantines unowned v1 data instead of exposing it as guest", () => {
  const storage = createMemoryStorage();
  const rawLegacy = JSON.stringify(legacyWithAccount());
  storage.setItem("ordax.native.workspace.v1", rawLegacy);
  const nativeStore = createNativeWorkspaceStore({ localStorage: storage });
  assert.equal(nativeStore.load().areas[0].windows.length, 0);
  nativeStore.selectOwner({ state: "signed-out" });
  assert.equal(nativeStore.load().areas[0].windows.length, 0);
  const web = createWebWorkspaceStore({ localStorage: storage }).load();
  assert.equal(web.areas[0].windows.length, 0);
  assert.equal(storage.raw("ordax.native.workspace.v1"), rawLegacy);
  assert.equal(storage.raw("ordax.native.workspace.v2"), undefined);
  assert.equal(storage.raw("ordax.native.workspace.v2.guest"), undefined);
  assert.equal(storage.raw("ordax.workspace.v2"), undefined);
});

test("Web and Native v2 stores persist independently", () => {
  const storage = createMemoryStorage();
  const windowRef = { localStorage: storage };
  const webStore = createWebWorkspaceStore(windowRef);
  const nativeStore = createNativeWorkspaceStore(windowRef);
  nativeStore.selectOwner({ state: "signed-out" });
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  const snapshot = createWorkspaceSnapshot(state);
  webStore.save(snapshot);

  assert.equal(createWebWorkspaceStore(windowRef).load().areas[0].windows.length, 1);
  assert.equal(createNativeWorkspaceStore(windowRef).load().areas[0].windows.length, 0);
  assert.equal(typeof storage.raw("ordax.workspace.v2"), "string");
  assert.equal(storage.raw("ordax.native.workspace.v2"), undefined);

  nativeStore.save(snapshot);
  const reopened = createNativeWorkspaceStore(windowRef);
  reopened.selectOwner({ state: "signed-out" });
  assert.equal(reopened.load().areas[0].windows.length, 1);
  assert.equal(typeof storage.raw("ordax.native.workspace.v2.guest"), "string");
  assert.equal(storage.raw("ordax.native.workspace.v2"), undefined);
});


test("Central and desktop are session presentation without changing the workspace record", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });
  const areaBefore = getActiveArea(state);
  const persisted = createWorkspaceSnapshot(state);
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" });
  assert.equal(state.presentation, "desktop");
  assert.deepEqual(getActiveArea(state), areaBefore);
  assert.deepEqual(createWorkspaceSnapshot(state), persisted);
  assert.equal(reduceSurfaceState(state, { type: "workspace.presentation", value: "invalid" }), state);
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "central" });
  assert.equal(state.presentation, "central");
  assert.deepEqual(getActiveArea(state), areaBefore);
  assert.equal(createSurfaceState({ capabilityIds: [], connectivity: "unknown" }, {}, persisted).presentation, "central");
});


test("desktop rail stays collapsed without changing windows or persisted workspace", () => {
  let state = baseline();
  assert.equal(state.sidebarMode, "auto");
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });
  const persisted = createWorkspaceSnapshot(state);
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" });
  assert.equal(state.sidebarMode, "collapsed");
  state = reduceSurfaceState(state, { type: "workspace.sidebar", value: "expanded" });
  assert.equal(state.sidebarMode, "collapsed");
  assert.equal(reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" }), state);
  assert.equal(reduceSurfaceState(state, { type: "workspace.sidebar", value: "invalid" }), state);
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "central" });
  assert.equal(state.sidebarMode, "auto");
  state = reduceSurfaceState(state, { type: "workspace.sidebar", value: "expanded" });
  assert.equal(state.sidebarMode, "expanded");
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" });
  assert.equal(state.sidebarMode, "collapsed");
  assert.deepEqual(createWorkspaceSnapshot(state), persisted);
});


test("presentation destination is immutable, contextual and rejects unknown views", () => {
  assert.deepEqual(presentationDestination("central"), { target: "desktop", labelId: "shell.presentation.desktop" });
  assert.deepEqual(presentationDestination("desktop"), { target: "central", labelId: "shell.presentation.central" });
  assert.equal(Object.isFrozen(presentationDestination("central")), true);
  assert.throws(() => presentationDestination("unknown"), TypeError);
});

test("Native toggle changes destination and locale without replacing its control", () => {
  const attributes = new Map();
  let iconUpdates = 0;
  let iconMarkup = "";
  const icon = { set innerHTML(value) { iconUpdates++; iconMarkup = value; } };
  const button = {
    dataset: {}, title: "",
    setAttribute: (key, value) => attributes.set(key, value),
    querySelector: () => icon,
  };
  const localization = { translate: id => `en:${id}` };
  syncDesktopPresentationToggle(button, "central", localization);
  assert.equal(attributes.get("aria-pressed"), "false");
  assert.equal(attributes.get("aria-label"), "en:shell.presentation.desktop");
  assert.equal(button.dataset.presentationDestination, "desktop");
  assert.match(iconMarkup, /M8 21h8/);
  syncDesktopPresentationToggle(button, "central", { translate: id => `pt:${id}` });
  assert.equal(button.title, "pt:shell.presentation.desktop");
  assert.equal(iconUpdates, 1);
  syncDesktopPresentationToggle(button, "desktop", localization);
  assert.equal(attributes.get("aria-pressed"), "true");
  assert.equal(button.dataset.presentationDestination, "central");
  assert.match(iconMarkup, /width="7"/);
  assert.equal(iconUpdates, 2);
});

test("area close removes the area, never the last one, and never reuses its id", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "area.create" });
  assert.equal(state.activeAreaId, "area-3");
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" });

  // Closing a non-active area keeps the current area and its windows.
  const kept = reduceSurfaceState(state, { type: "area.close", areaId: "area-1" });
  assert.deepEqual(kept.areas.map((area) => area.id), ["area-2", "area-3"]);
  assert.equal(kept.activeAreaId, "area-3");
  assert.equal(active(kept).windows.length, 1);

  // Closing the active area falls back to a surviving neighbour.
  const closed = reduceSurfaceState(kept, { type: "area.close", areaId: "area-3" });
  assert.deepEqual(closed.areas.map((area) => area.id), ["area-2"]);
  assert.equal(closed.activeAreaId, "area-2");
  assert.equal(closed.areas[0].windows.length, 0);

  // The last remaining area can never be closed.
  assert.equal(reduceSurfaceState(closed, { type: "area.close", areaId: "area-2" }), closed);
  // Unknown areas are a no-op.
  assert.equal(reduceSurfaceState(closed, { type: "area.close", areaId: "area-99" }), closed);

  // A later create never reuses the closed area's id, and the snapshot
  // round-trips through the persisted workspace contract.
  const recreated = reduceSurfaceState(closed, { type: "area.create" });
  assert.equal(recreated.activeAreaId, "area-4");
  const recovered = baseline(createWorkspaceSnapshot(recreated));
  assert.deepEqual(recovered.areas.map((area) => area.id), ["area-2", "area-4"]);
});


test("window creation is bounded by the persisted workspace contract", () => {
  const catalog = createAppRuntimeCatalog({
    builtIns: [{
      id: "notes",
      singleton: false,
      requiredCapabilities: [],
      panels: [],
      component: { id: "notes", kind: "app" },
    }],
  });
  let state = createSurfaceState(
    { capabilityIds: [], connectivity: "online" }, {}, null, catalog,
  );
  for (let index = 0; index < MAX_WORKSPACE_WINDOWS + 8; index += 1) {
    state = reduceSurfaceState(state, { type: "app.launch", appId: "notes" }, catalog);
  }
  assert.equal(active(state).windows.length, MAX_WORKSPACE_WINDOWS);
  // Launching past the cap focuses the newest existing window instead of
  // creating state that snapshot/persist would reject.
  assert.equal(active(state).activeWindowId, `notes:${MAX_WORKSPACE_WINDOWS}`);
  assert.equal(createWorkspaceSnapshot(state).areas[0].windows.length, MAX_WORKSPACE_WINDOWS);
});

test("window move clamps coordinates to the persisted workspace bound", () => {
  let state = baseline();
  state = reduceSurfaceState(state, { type: "app.launch", appId: "account" });
  state = reduceSurfaceState(state, { type: "window.maximize", windowId: "account" });
  state = reduceSurfaceState(state, {
    type: "window.move",
    windowId: "account",
    x: MAX_WORKSPACE_COORDINATE + 500_000,
    y: MAX_WORKSPACE_COORDINATE + 1,
  });
  assert.equal(active(state).windows[0].positionX, MAX_WORKSPACE_COORDINATE);
  assert.equal(active(state).windows[0].positionY, MAX_WORKSPACE_COORDINATE);
  assert.equal(
    createWorkspaceSnapshot(state).areas[0].windows[0].positionX,
    MAX_WORKSPACE_COORDINATE,
  );
});
