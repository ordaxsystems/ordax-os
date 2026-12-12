import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function zIndex(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rule = css.match(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`));
  assert.ok(rule, `missing rule ${selector}`);
  const value = rule[1].match(/z-index\s*:\s*(-?\d+)/);
  assert.ok(value, `missing z-index in ${selector}`);
  return Number(value[1]);
}

test("native tooltip paints below every transient layer", () => {
  const hint = zIndex(read("system/surface/ui/sidebar-hints.css"), ".ordax-sidebar-hint");
  const surface = read("system/surface/ui/surface.css");
  const identity = read("system/surface/ui/identity.css");
  assert.ok(hint > zIndex(identity, ".ordax-rail"), "hint above rail");
  assert.ok(hint < zIndex(surface, ".ordax-launcher"), "hint below launcher/power");
  assert.ok(hint < zIndex(surface, ".ordax-quick-panel-layer"), "hint below quick panels");
  assert.ok(
    hint < zIndex(identity, ".meridian-native-workspace .ordax-native-navigation-menu"),
    "hint below navigation menu",
  );
});

test("central start menu overlay covers rail and collapse, content above overlay", () => {
  const central = read("system/surface/workspace/components/central/styles.css");
  const overlay = zIndex(central, ".window-workspace .meridian-navigation-overlay");
  const menu = zIndex(central, ".window-workspace .desktop-start-menu");
  assert.ok(overlay > zIndex(central, ".window-workspace .workspace-sidebar"));
  assert.ok(overlay > zIndex(central, ".sidebar-collapse"));
  assert.ok(menu > overlay);
});

test("central tooltip stays below navigation, overlay and menu", () => {
  const central = read("system/surface/workspace/components/central/styles.css");
  const hint = zIndex(central, ".window-workspace .ordax-sidebar-hint");
  assert.ok(hint > zIndex(central, ".workspace-windows"));
  assert.ok(hint < zIndex(central, ".window-workspace .workspace-navigation"));
  assert.ok(hint < zIndex(central, ".window-workspace .meridian-navigation-overlay"));
});

test("dialog overlay class is wired from the start menu", () => {
  const dialog = read("system/surface/workspace/components/ui/dialog.tsx");
  assert.match(dialog, /overlayClassName\?: string/);
  assert.match(dialog, /<DialogOverlay className=\{overlayClassName\} \/>/);
  const navigation = read(
    "system/surface/workspace/components/central/meridian-navigation.tsx",
  );
  assert.match(navigation, /overlayClassName="meridian-navigation-overlay"/);
});

test("every fixed layer in ui declares its stacking level or its owner", () => {
  // Fixed layers without their own z-index are only allowed inside an owner
  // that already declares the level: the notification panel inside the
  // quick-panel layer, the display-scale root, and first-run footers inside
  // the first-run overlay.
  const allowed = new Set([
    ".ordax-quick-panel-notifications",
    "html[data-ordax-display-scale] #ordax-root",
    "html[data-ordax-display-scale] body",
    '.ordax-first-run[data-first-run-step="ready"] .ordax-first-run-footer',
  ]);
  const uiDir = join(root, "system/surface/ui");
  for (const name of readdirSync(uiDir)) {
    if (!name.endsWith(".css")) continue;
    const css = readFileSync(join(uiDir, name), "utf8");
    for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const selector = match[1].trim().split("\n").at(-1).trim();
      if (!/position\s*:\s*fixed/.test(match[2])) continue;
      if (/z-index\s*:/.test(match[2])) continue;
      assert.ok(allowed.has(selector), `${name}: fixed layer without z-index: ${selector}`);
    }
  }
});
