import assert from "node:assert/strict";
import test from "node:test";
import { createSurfaceState, reduceSurfaceState } from "../system/surface/ui/surface-state.mjs";

const win = (id, appId, ordinal, minimized) => ({
  id, appId, minimized, maximized: false, placementOrdinal: ordinal,
  positionX: null, positionY: null, target: null,
});

const RECORD = {
  activeAreaId: "area-1", nextAreaOrdinal: 2,
  areas: [{
    id: "area-1", ordinal: 1, activeWindowId: "settings", nextWindowOrdinal: 3,
    windows: [win("system", "system", 1, true), win("settings", "settings", 2, false)],
  }],
};

test("a start brings back open windows but not panels the owner had put away", () => {
  const state = createSurfaceState({ connectivity: "online", capabilityIds: [] }, {}, RECORD);
  assert.deepEqual(state.areas[0].windows.map((item) => item.appId), ["settings"]);
  assert.equal(state.areas[0].nextWindowOrdinal, 3);
});

test("the owner's record opened after sign-in follows the same rule; a live peer's record does not", () => {
  const empty = createSurfaceState({ connectivity: "online", capabilityIds: [] });
  const apps = (extra) => reduceSurfaceState(empty, { type: "workspace.restore", record: RECORD, ...extra })
    .areas[0].windows.map((item) => item.appId);
  assert.deepEqual(apps({ opening: true }), ["settings"]);
  assert.deepEqual(apps({}), ["system", "settings"]);
});
