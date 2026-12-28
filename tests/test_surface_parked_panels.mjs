import assert from "node:assert/strict";
import test from "node:test";
import { createSurfaceState } from "../system/surface/ui/surface-state.mjs";

const win = (id, appId, ordinal, minimized) => ({
  id, appId, minimized, maximized: false, placementOrdinal: ordinal,
  positionX: null, positionY: null, target: null,
});

test("a start brings back open windows but not panels the owner had put away", () => {
  const state = createSurfaceState({ connectivity: "online", capabilityIds: [] }, {}, {
    activeAreaId: "area-1", nextAreaOrdinal: 2,
    areas: [{
      id: "area-1", ordinal: 1, activeWindowId: "settings", nextWindowOrdinal: 3,
      windows: [win("system", "system", 1, true), win("settings", "settings", 2, false)],
    }],
  });
  assert.deepEqual(state.areas[0].windows.map((item) => item.appId), ["settings"]);
  assert.equal(state.areas[0].nextWindowOrdinal, 3);
});
