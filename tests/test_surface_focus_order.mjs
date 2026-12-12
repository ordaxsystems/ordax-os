import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

// Focus order rule: sequential focus order is DOM order, and a non-modal
// transient layer closes when sequential focus leaves the layer and its
// trigger. It must never stay open covering the control focus moved to
// while aria-expanded still claims it is the current context. Closing on
// focus departure never restores focus; focus on the layer's own trigger
// (Shift+Tab back) keeps it open. Modal layers keep their trap instead.
const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const surface = read("system/surface/ui/surface.mjs");
const power = read("system/surface/ui/power-controls.mjs");
const panels = read("system/surface/ui/system-tray-quick-panels.mjs");
const store = read("system/surface/workspace/components/store/presentation/app.js");
const switcher = read("system/surface/ui/space-switcher-controls.mjs");

function surfaceSources() {
  const base = new URL("../system/surface/", import.meta.url);
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const url = new URL(`${entry.name}${entry.isDirectory() ? "/" : ""}`, dir);
      if (entry.isDirectory()) walk(url);
      else if (/\.(mjs|js|tsx|ts|css)$/.test(entry.name)) files.push(url);
    }
  };
  walk(base);
  return files.map((url) => readFileSync(url, "utf8"));
}

test("sequential order is DOM order: no positive tabindex or visual reorder", () => {
  const sources = surfaceSources();
  assert.ok(sources.length > 100, "inventory: surface sources scanned");
  for (const source of sources) {
    assert.doesNotMatch(source, /tabindex\s*=\s*["']?[1-9]/);
    assert.doesNotMatch(source, /tabIndex=\{[1-9]/);
    assert.doesNotMatch(source, /\.tabIndex\s*=\s*[1-9]/);
    assert.doesNotMatch(source, /^\s*order\s*:\s*-?\d/m);
    assert.doesNotMatch(source, /row-reverse|column-reverse/);
  }
});

test("launcher, navigation and area menu close when focus leaves", () => {
  assert.match(surface, /const onFocusIn = \(event\) => \{/);
  assert.match(surface, /root\.addEventListener\("focusin", onFocusIn\)/);
  assert.match(surface, /root\.removeEventListener\("focusin", onFocusIn\)/);
  assert.match(
    surface,
    /!areaMenu\.hidden && !areaMenu\.contains\(target\) && !areaMenuToggle\.contains\(target\)/,
  );
  assert.match(surface, /!navigationMenu\.contains\(target\)/);
  assert.match(surface, /!target\.closest\("\[data-navigation-menu-toggle\]"\)/);
  assert.match(surface, /closeNativeNavigation\(\);/);
  assert.match(surface, /state\.launcherOpen && !launcher\.contains\(target\)/);
  assert.match(surface, /!target\.closest\("\[data-launcher-toggle\]"\)/);
  assert.match(surface, /dispatch\(\{ type: "launcher\.close" \}\)/);
});

test("power menu and tray quick panels close when focus leaves", () => {
  assert.match(power, /const onRootFocusIn = \(event\) => \{/);
  assert.match(power, /overlay\.contains\(event\.target\) \|\| toggle\.contains\(event\.target\)/);
  assert.match(power, /root\.addEventListener\("focusin", onRootFocusIn\)/);
  assert.match(power, /root\.removeEventListener\("focusin", onRootFocusIn\)/);
  // An armed destructive confirmation is a modal decision: focus departure
  // must not dismiss it, exactly like an outside click.
  assert.match(power, /if \(!open \|\| confirming !== null \|\| pending !== null\) return;/);
  assert.match(panels, /const onFocusIn = \(event\) => \{/);
  assert.match(panels, /panel\?\.contains\(event\.target\)/);
  assert.match(
    panels,
    /closest\?\.\("\[data-quick-panel-toggle\]"\)\?\.dataset\.quickPanelToggle === activeId/,
  );
  // Closing on departure must not steal focus back to the trigger.
  assert.match(panels, /close\(\{ restore: false \}\);\n  \};/);
  assert.match(panels, /root\.addEventListener\("focusin", onFocusIn\)/);
  assert.match(panels, /root\.removeEventListener\("focusin", onFocusIn\)/);
});

test("store sidebar closes when focus leaves; switcher stays the model", () => {
  assert.match(store, /listen\(root,'focusin'/);
  assert.match(store, /sidebar\.contains\(e\.target\)\|\|\$\('menu-toggle'\)\.contains\(e\.target\)/);
  assert.match(store, /sidebar\.classList\.remove\('is-open'\)/);
  assert.match(switcher, /const onFocusIn = \(event\) => \{\n    if \(open && !originatedInside\(event\)\) close\(\);/);
});
