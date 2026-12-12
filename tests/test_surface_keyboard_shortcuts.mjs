import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { shouldSubmitTextInputOnEnter } from "../system/surface/ui/keyboard-submit.mjs";

// Keyboard shortcut sweep trap: one Escape closes only the layer that owns
// focus, and Enter never submits while an IME composition is being confirmed.
const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

test("Enter submit guard rejects IME composition confirmation", () => {
  assert.equal(shouldSubmitTextInputOnEnter({ key: "Enter" }), true);
  assert.equal(shouldSubmitTextInputOnEnter({ key: "Enter", isComposing: true }), false);
  assert.equal(shouldSubmitTextInputOnEnter({ key: "Enter", keyCode: 229 }), false);
  assert.equal(shouldSubmitTextInputOnEnter({ key: "a" }), false);
});

test("every text Enter handler goes through the IME submit guard", () => {
  const handlers = [
    "system/surface/ui/first-run.mjs",
    "system/surface/ui/network-quick-panel.mjs",
    "system/surface/ui/settings-overview-controls.mjs",
    "system/surface/ui/store-overview-controls.mjs",
    "system/surface/ui/surface.mjs",
    "system/surface/workspace/components/intelligence/surface.tsx",
  ];
  for (const path of handlers) {
    const source = read(path);
    assert.match(source, /shouldSubmitTextInputOnEnter/, `${path} must use the shared IME Enter guard`);
    assert.doesNotMatch(
      source,
      /key === ["']Enter["']|key !== ["']Enter["']/,
      `${path} must not compare Enter directly, bypassing IME composition`,
    );
  }
});

test("Escape layers are scoped to the layer that owns focus", () => {
  const surface = read("system/surface/ui/surface.mjs");
  assert.match(
    surface,
    /event\.key === "Escape" && !navigationMenu\.hidden\s*\n?\s*&& \(navigationMenu\.contains\(event\.target\)/,
    "navigation Escape must only fire from inside the navigation layer",
  );
  assert.match(
    surface,
    /event\.key === "Escape" && !areaMenu\.hidden\s*\n?\s*&& \(areaMenu\.contains\(event\.target\)/,
    "area menu Escape must only fire from inside the area layer",
  );
  const power = read("system/surface/ui/power-controls.mjs");
  // Power already scopes Escape to its layer (capture + stopPropagation so
  // the same Escape never also reaches launcher/navigation handlers).
  assert.match(
    power,
    /if \(!overlay\.contains\(event\.target\) && !toggle\.contains\(event\.target\)\) return;/,
    "power Escape must only fire from inside the power layer",
  );
  assert.match(power, /event\.stopPropagation\(\);[\s\S]*?closeMenu\(\{ restoreFocus: true \}\);/);
});

test("Ctrl+K is discoverable to assistive technology", () => {
  for (const path of [
    "system/surface/ui/desktop-shell.mjs",
    "system/surface/workspace/components/central/meridian-navigation.tsx",
  ]) {
    assert.match(read(path), /aria-keyshortcuts="Control\+K"/, `${path} must expose Ctrl+K`);
  }
});

test("document Escape handlers respect an already-consumed Escape", () => {
  for (const path of [
    "system/surface/ui/space-switcher-controls.mjs",
    "system/surface/ui/sidebar-hints.mjs",
  ]) {
    assert.match(
      read(path),
      /event\.defaultPrevented/,
      `${path} runs after root handlers and must not close a second layer`,
    );
  }
});
