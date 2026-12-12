import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import test from "node:test";

import { applyAccessibilityPreferences } from "../system/services/preferences/accessibility.mjs";

function fakeElement() {
  const attributes = new Map();
  return {
    getAttribute: (name) => attributes.get(name) ?? null,
    setAttribute: (name, value) => attributes.set(name, String(value)),
  };
}

test("accessibility owner projects saved contrast/motion and falls back on invalid", () => {
  const element = fakeElement();
  applyAccessibilityPreferences(element, {
    "accessibility.contrast": "high",
    "accessibility.motion": "reduced",
  });
  assert.equal(element.getAttribute("data-ordax-contrast"), "high");
  assert.equal(element.getAttribute("data-ordax-motion"), "reduced");
  applyAccessibilityPreferences(element, {
    "accessibility.contrast": "unsupported",
    "accessibility.motion": 42,
  });
  assert.equal(element.getAttribute("data-ordax-contrast"), "standard");
  assert.equal(element.getAttribute("data-ordax-motion"), "standard");
  applyAccessibilityPreferences(element, null);
  assert.equal(element.getAttribute("data-ordax-contrast"), "standard");
  assert.equal(element.getAttribute("data-ordax-motion"), "standard");
});

const APPLICATION_POINTS = Object.freeze({
  // Early composition application: boot/gate/lock/first-run inherit the choice.
  "system/composition/web/main.tsx": "applyAccessibilityPreferences(document.documentElement, preferences.getSnapshot())",
  "system/composition/native/main.mjs": "applyAccessibilityPreferences(document.documentElement, preferenceStore.load())",
  // Live projection on later changes.
  "system/surface/ui/surface.mjs": "applyAccessibilityPreferences(root, state.preferences)",
  "system/surface/workspace/components/central/preferences-context.tsx": "applyAccessibilityPreferences(root, snapshot)",
});

function sourceFiles(dir) {
  return readdirSync(dir).flatMap((entry) => {
    const path = `${dir}/${entry}`;
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(mjs|tsx|ts)$/.test(entry) ? [path] : [];
  });
}

test("every shell/composition projects accessibility through the single owner", () => {
  for (const [path, call] of Object.entries(APPLICATION_POINTS)) {
    assert.ok(readFileSync(path, "utf8").includes(call), `${path} must apply via owner`);
  }
  // No second writer of the presentation attributes outside the owner module.
  const writers = sourceFiles("system").filter((path) => {
    if (path === "system/services/preferences/accessibility.mjs") return false;
    const source = readFileSync(path, "utf8");
    return /setAttribute\(\s*['"]data-ordax-(contrast|motion)['"]/.test(source)
      || /dataset\.ordax(Contrast|Motion)\s*=/.test(source)
      || /syncDataset\([^,]+,\s*"(ordaxContrast|ordaxMotion)"/.test(source)
      || /['"]data-ordax-(contrast|motion)['"]\s*:/.test(source);
  });
  assert.deepEqual(writers, []);
});
