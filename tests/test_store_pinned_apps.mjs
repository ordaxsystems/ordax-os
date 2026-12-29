import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  PINNED_APPS_MAX, PINNED_APPS_PREFERENCE_ID, pinnedAppsPreference,
  readPinnedAppIds, togglePinnedAppValue,
} from "../system/services/preferences/pinned-apps.mjs";
import { getPreferenceDefinition } from "../system/services/preferences/catalog.mjs";
import { storeEntryOpenAvailable } from "../system/surface/ui/store-entry-presentation.mjs";

test("pinned apps preference validates, toggles and caps", () => {
  assert.equal(getPreferenceDefinition(PINNED_APPS_PREFERENCE_ID), pinnedAppsPreference);
  assert.deepEqual(readPinnedAppIds(""), []);
  assert.equal(togglePinnedAppValue("", "text-viewer"), "text-viewer");
  assert.equal(togglePinnedAppValue("text-viewer,notes", "text-viewer"), "notes");
  const full = Array.from({ length: PINNED_APPS_MAX }, (_, i) => `app-${i}`).join(",");
  assert.equal(togglePinnedAppValue(full, "one-more"), null);
  assert.throws(() => readPinnedAppIds("Text Viewer"), TypeError);
  assert.throws(() => readPinnedAppIds("notes,notes"), TypeError);
  assert.throws(() => togglePinnedAppValue("", "../escape"), TypeError);
});

test("only openable installed entries can be pinned or opened", () => {
  assert.equal(storeEntryOpenAvailable({ state: "installed", installedVersion: "1.0.0" }), true);
  assert.equal(storeEntryOpenAvailable({ state: "available", installedVersion: null }), false);
  assert.equal(storeEntryOpenAvailable({ state: "blocked", installedVersion: "1.0.0" }), false);
});

test("store pin action, dock rendering and composition are wired", () => {
  const store = readFileSync(new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url), "utf8");
  assert.match(store, /data-store-pin-app|storePinApp/);
  assert.match(store, /aria-pressed/);
  assert.match(store, /if \(!canOpen\(pinApp\.dataset\.storePinApp\)\) return;\s+pinnedApps\.toggle\(pinApp\.dataset\.storePinApp\)/);
  const surface = readFileSync(new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  assert.match(surface, /data-dock-owner-pinned|dockOwnerPinned/);
  assert.match(surface, /readPinnedAppIds\(state\.preferences\[PINNED_APPS_PREFERENCE_ID\]/);
  const main = readFileSync(new URL("../system/composition/native/main.mjs", import.meta.url), "utf8");
  assert.match(main, /togglePinnedAppValue/);
});
