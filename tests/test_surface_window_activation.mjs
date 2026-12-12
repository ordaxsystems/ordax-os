import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import {
  createSurfaceState,
  getActiveArea,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";
import {
  desktopReducer,
  initialDesktopState,
} from "../system/surface/workspace/components/central/desktop-state.ts";

const read = (path) => readFile(new URL(path, import.meta.url), "utf8");

test("native activation: close/minimize of the active window activates the most recently used visible window", () => {
  let state = createSurfaceState({ capabilityIds: [], connectivity: "online" }, {}, null);
  const launch = (appId) => { state = reduceSurfaceState(state, { type: "app.launch", appId }); };
  launch("account");
  launch("settings");
  launch("store");
  state = reduceSurfaceState(state, { type: "window.focus", windowId: "account" });
  assert.equal(getActiveArea(state).activeWindowId, "account");
  state = reduceSurfaceState(state, { type: "window.minimize", windowId: "account" });
  assert.equal(getActiveArea(state).activeWindowId, "store");
  state = reduceSurfaceState(state, { type: "window.close", windowId: "store" });
  assert.equal(getActiveArea(state).activeWindowId, "settings");
  // A minimized window is never the active window.
  state = reduceSurfaceState(state, { type: "window.minimize", windowId: "settings" });
  assert.equal(getActiveArea(state).activeWindowId, null);
});

test("programmatic activation moves DOM focus to the window it raised", async () => {
  const surface = await read("../system/surface/ui/surface.mjs");
  const subscription = surface.slice(surface.indexOf("activationPort?.subscribe"));
  // Every pointer launch path (launcher click, dock restore, window
  // controls) calls focusActiveWindowOrWorkspace after dispatching. The
  // activation channel (Aura, notifications, update controls, MCP) used
  // to raise the window in state only: keyboard focus stayed in the
  // previously active window, now covered, and typing went there.
  assert.match(subscription, /type: "app\.launch"/);
  const launchAt = subscription.indexOf('type: "app.launch"');
  const focusAt = subscription.indexOf("focusActiveWindowOrWorkspace()");
  assert.ok(focusAt > launchAt, "activation follows its launch with DOM focus");
  // The follow is conditional on the activation really becoming the
  // active window, so a no-op launch never steals focus.
  assert.match(subscription, /activeWindow\?\.appId === activation\.appId/);
});

test("central activation: active is always a visible window and close returns to the previous one", () => {
  const dispatch = (state, type, title) => desktopReducer(state, { type, title });
  let state = dispatch(initialDesktopState, "open", "Aura");
  state = dispatch(state, "open", "Projetos");
  state = dispatch(state, "focus", "Aura");
  assert.equal(state.active, "Aura");
  state = dispatch(state, "close", "Aura");
  assert.equal(state.active, "Projetos");
  state = dispatch(state, "minimize", "Projetos");
  assert.equal(state.active, null);
  assert.ok(state.windows.every((window) => window.minimized));
});

test("keyboard focus activates windows and focus return runs on every window change", async () => {
  const [surface, windowLayer] = await Promise.all([
    read("../system/surface/ui/surface.mjs"),
    read("../system/surface/workspace/components/central/window-layer.tsx"),
  ]);
  // Native: tabbing into a background window raises it like a click does,
  // and the listener is removed on destroy.
  assert.match(surface, /const onWindowFocusIn = \(event\) => \{/);
  assert.match(surface, /root\.addEventListener\("focusin", onWindowFocusIn\)/);
  assert.match(surface, /root\.removeEventListener\("focusin", onWindowFocusIn\)/);
  assert.match(surface, /dispatch\(\{ type: "window\.focus", windowId: windowNode\.dataset\.windowId \}\)/);
  // Central: minimizing/closing a non-active pane or collapsing the compact
  // strip must re-run focus return even when the active window is unchanged.
  assert.match(windowLayer, /\}, \[state\.active, activeWindow, state\.windows, state\.compactCollapsed\]\);/);
  // Central panes already activate on focus; keep both entry points.
  assert.match(windowLayer, /onFocus=\{\(\) => \{ if \(state\.active !== window\.title\) dispatch\(\{ type: 'focus', title: window\.title \}\); \}\}/);
});
