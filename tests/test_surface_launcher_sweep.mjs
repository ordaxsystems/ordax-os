import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";

import { createAppRuntimeCatalog } from "../system/apps/runtime-catalog.mjs";
import { defineExternalFirstPartyApp } from "../system/apps/external-app-definition.mjs";
import { createSurfaceState, getActiveArea, reduceSurfaceState }
  from "../system/surface/ui/surface-state.mjs";

const externalApp = (id, title, monogram) => defineExternalFirstPartyApp(
  {
    id, title, kind: "app", version: "1.0.0", releaseMode: "component-slot",
    criticality: "optional", failureDomain: "app", restartScope: "component",
    healthMode: "runtime", owner: "ordaxsystems/ordax-apps", dependencies: [],
  },
  {
    schema: "ordax.app-presentation-manifest/1", appId: id, appVersion: "1.0.0",
    authority: "none", sourceLocale: "pt-BR", description: `${title}.`,
    monogram, singleton: true, translations: {},
  },
);

async function surfaceRender(name, nextName) {
  const surface = await readFile(
    new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8",
  );
  return surface.slice(surface.indexOf(name), surface.indexOf(nextName));
}

test("launcher grid follows catalog order and monogram after a catalog sync", async () => {
  const render = await surfaceRender(
    "const renderLauncher", "const renderWindows",
  );
  assert.match(
    render,
    /syncAppIcon\(button\.querySelector\("\.ordax-app-mark"\), app\)/,
    "reused tile syncs its picture, not only title/description",
  );
  assert.match(
    render,
    /currentOrder\.some\(\(button, index\) => button !== orderedButtons\[index\]\)/,
    "grid compares DOM order against catalog order",
  );
  assert.match(
    render,
    /child\) => !child\.dataset\?\.launchApp\) \?\? null;\s+for \(const button of orderedButtons\) appLauncher\.insertBefore\(button, rest\)/,
    "grid moves tiles into catalog order when it changed, before what is not an app",
  );
  assert.match(
    render,
    /focusedButton\.focus\(\{ preventScroll: true \}\)/,
    "reordering restores focus the move dropped",
  );
});

test("navigation installed apps follow catalog order, not arrival order", async () => {
  const render = await surfaceRender(
    "const renderNativeNavigationInstalledApps", "const renderSidebar",
  );
  assert.match(
    render,
    /currentOrder\.some\(\(button, index\) => button !== orderedButtons\[index\]\)/,
    "installed slot compares DOM order against catalog order",
  );
  assert.match(
    render,
    /for \(const button of orderedButtons\) slot\.appendChild\(button\)/,
    "installed slot moves items into catalog order when it changed",
  );
});

test("catalog order is canonical and reopening a singleton never duplicates", () => {
  const catalog = createAppRuntimeCatalog({
    external: [externalApp("zebra", "Zebra", "ZB"), externalApp("alpha", "Alfa", "AL")],
  });
  assert.deepEqual(
    catalog.list().map((app) => app.id),
    ["settings", "account", "store", "system", "alpha", "zebra"],
    "external apps sort by id after the built-ins",
  );
  const host = { capabilityIds: [], connectivity: "online" };
  let state = createSurfaceState(host, {}, null, catalog);
  state = reduceSurfaceState(state, { type: "app.launch", appId: "alpha" }, catalog);
  state = reduceSurfaceState(state, { type: "app.launch", appId: "settings" }, catalog);
  state = reduceSurfaceState(state, { type: "app.launch", appId: "alpha" }, catalog);
  assert.deepEqual(
    getActiveArea(state).windows.map((window) => window.id).sort(),
    ["alpha", "settings"],
    "relaunch focuses the existing singleton window",
  );
  assert.equal(getActiveArea(state).activeWindowId, "alpha");
});

test("a downloaded app never shows its initials where the shell has a drawing", async () => {
  const surface = await readFile(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  assert.equal(surface.match(/syncAppIcon\(icon, app\);/g).length, 4,
    "home shortcuts, menu, open windows and dock share one rule");
  assert.doesNotMatch(surface, /icon\.textContent = app\.monogram/);
  const { getNativeAppGlyphMarkup } = await import("../system/surface/ui/desktop-shell.mjs");
  assert.match(getNativeAppGlyphMarkup("internet"), /^<svg /);
  assert.equal(getNativeAppGlyphMarkup("someone-elses-app"), "");
});
