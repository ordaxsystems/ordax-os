import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { orderDockWindows } from "../system/services/surface/dock-navigation.mjs";
import {
  createSurfaceState,
  getActiveArea,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";
import { createAppRuntimeCatalog } from "../system/apps/runtime-catalog.mjs";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

test("dock order follows the stable placement ordinal, not z-order focus churn", () => {
  const entry = (id) => ({
    id,
    component: { id, kind: "app" },
    singleton: false,
    requiredCapabilities: [],
    panels: [],
  });
  const catalog = createAppRuntimeCatalog({ builtIns: [entry("alpha"), entry("beta"), entry("gama")] });
  let state = createSurfaceState({ capabilityIds: [], connectivity: "online" }, {}, null, catalog);
  for (const appId of ["alpha", "beta", "gama"]) {
    state = reduceSurfaceState(state, { type: "app.launch", appId }, catalog);
  }
  const dockOrder = () => orderDockWindows(
    getActiveArea(state).windows,
    (windowState) => windowState.placementOrdinal,
  ).map((windowState) => windowState.appId);
  assert.deepEqual(dockOrder(), ["alpha", "beta", "gama"]);
  // Focusing moves the window to the top of the z-order; the dock must not jump.
  state = reduceSurfaceState(state, { type: "window.focus", windowId: "alpha:1" }, catalog);
  assert.deepEqual(getActiveArea(state).windows.map((item) => item.appId), ["beta", "gama", "alpha"]);
  assert.deepEqual(dockOrder(), ["alpha", "beta", "gama"]);
  state = reduceSurfaceState(state, { type: "window.minimize", windowId: "alpha:1" }, catalog);
  assert.deepEqual(dockOrder(), ["alpha", "beta", "gama"]);
});

test("orderDockWindows is stable for windows without an ordinal yet", () => {
  const windows = [{ title: "b" }, { title: "a", dockOrdinal: 1 }, { title: "c" }];
  assert.deepEqual(
    orderDockWindows(windows, (windowState) => windowState.dockOrdinal).map((item) => item.title),
    ["a", "b", "c"],
  );
  assert.deepEqual(windows.map((item) => item.title), ["b", "a", "c"], "input is not mutated");
});

test("both dock owners render through the shared stable order and honest indicators", async () => {
  const [surface, navigation, desktopState, meridianCss] = await Promise.all([
    read("system/surface/ui/surface.mjs"),
    read("system/surface/workspace/components/central/meridian-navigation.tsx"),
    read("system/surface/workspace/components/central/desktop-state.ts"),
    read("system/surface/ui/meridian.css"),
  ]);
  // Native dock and Home running list share the ordinal order.
  assert.match(surface, /orderDockWindows\(area\.windows, \(windowState\) => windowState\.placementOrdinal\)/);
  assert.doesNotMatch(surface, /const open = area\.windows\.filter/);
  // Web windows carry a stable dock ordinal assigned once at creation.
  assert.match(desktopState, /dockOrdinal: number/);
  assert.match(desktopState, /dockOrdinal: Math\.max\(0, \.\.\.state\.windows\.map\(w => w\.dockOrdinal \?\? 0\)\) \+ 1/);
  assert.match(navigation, /orderDockWindows\(/);
  // data-pinned names pin membership; the running dot keys off data-open.
  assert.match(navigation, /data-pinned=\{item\.pinned\}/);
  assert.match(navigation, /data-open=\{!!window\}/);
  assert.doesNotMatch(navigation, /data-pinned=\{!window\}/);
  assert.match(meridianCss, /\.desktop-task\[data-open="true"\]\)::after/);
  assert.doesNotMatch(meridianCss, /desktop-task\[data-pinned="false"\]/);
  // The accessible name matches the window state instead of always "restore".
  assert.doesNotMatch(navigation, /aria-label=\{window\?t\('web\.central\.dock\.restoreAria'/);
  assert.match(navigation, /window\.minimized\?'web\.central\.dock\.restoreAria'/);
});
