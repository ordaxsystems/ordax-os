import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("quick-panel trigger click remains the outside click for other layers", () => {
  const quickPanels = read("system/surface/ui/system-tray-quick-panels.mjs");
  // The capture-phase trigger handler must not swallow the click: launcher,
  // navigation, area menu and the power menu dismiss on outside click, and
  // the Space switcher dismisses on document click. Stopping propagation
  // left them open under (the power menu, above) the panel taking focus.
  assert.doesNotMatch(quickPanels, /stopPropagation/);
  assert.match(quickPanels, /data-quick-panel-toggle/);
});

test("Ctrl+K navigation paints above the layers it stacks over", () => {
  const identity = read("system/surface/ui/identity.css");
  const surface = read("system/surface/ui/surface.css");
  const navigationZ = Number(
    identity.match(/\.ordax-native-navigation-menu \{[^}]*z-index:\s*(\d+)/)?.[1],
  );
  const launcherZ = Number(
    surface.match(/\.ordax-launcher \{\s*position: absolute;\s*z-index:\s*(\d+)/)?.[1],
  );
  const quickPanelZ = Number(
    surface.match(/\.ordax-quick-panel-layer \{\s*position: fixed;\s*z-index:\s*(\d+)/)?.[1],
  );
  assert.ok(Number.isFinite(navigationZ) && Number.isFinite(launcherZ) && Number.isFinite(quickPanelZ));
  // Navigation opens over the power menu (an .ordax-launcher appended after
  // the quick-panel layer) and over quick panels by keyboard, taking focus;
  // at equal z-index DOM order painted the covered layer above it.
  assert.ok(navigationZ > launcherZ, `navigation z ${navigationZ} must exceed launcher/power z ${launcherZ}`);
  assert.ok(navigationZ > quickPanelZ, `navigation z ${navigationZ} must exceed quick-panel z ${quickPanelZ}`);
});

test("modal layers stay above every transient layer", () => {
  const firstRun = read("system/surface/ui/first-run.css");
  const lock = read("system/surface/ui/local-session-lock.css");
  const firstRunZ = Number(firstRun.match(/\.ordax-first-run \{[^}]*z-index:\s*(\d+)/)?.[1]);
  const lockZ = Number(lock.match(/\.ordax-local-session-lock \{[^}]*z-index:\s*(\d+)/)?.[1]);
  assert.ok(firstRunZ > 1000 && lockZ > 1000);
});
