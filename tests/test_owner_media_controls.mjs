import assert from "node:assert/strict";
import test from "node:test";
import {
  applyAppearance, loadAppearance, shortcutMatches,
} from "../system/surface/ui/owner-media-controls.mjs";

test("shortcut matching is exact about modifiers", () => {
  assert.equal(shortcutMatches(
    { ctrlKey: true, shiftKey: true, altKey: false, key: "S" }, "ctrl+shift+s"), true);
  assert.equal(shortcutMatches(
    { ctrlKey: true, shiftKey: false, altKey: false, key: "s" }, "ctrl+shift+s"), false);
});

test("appearance persists and validates", () => {
  const store = new Map();
  const storage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
  };
  const root = { style: {}, dataset: {} };
  applyAppearance(root, { fontScale: 1.15, theme: "light", shortcuts: {} }, storage);
  assert.equal(root.style.fontSize, "18px");
  assert.equal(root.dataset.ordaxTheme, "light");
  assert.equal(loadAppearance(storage).fontScale, 1.15);
  store.set("ordax.owner-appearance.v1", "{quebrado");
  assert.equal(loadAppearance(storage).theme, "dark");
});
