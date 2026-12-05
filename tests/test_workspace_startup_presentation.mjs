import assert from "node:assert/strict";
import test from "node:test";

import { getPreferenceDefinition, recoverPreferenceSnapshot } from "../system/services/preferences/catalog.mjs";
import {
  LAST_PRESENTATION_PREFERENCE_ID,
  STARTUP_PRESENTATION_PREFERENCE_ID,
  resolveStartupPresentation,
} from "../system/services/preferences/workspace-presentation.mjs";
import {
  createSurfaceState,
  createWorkspaceSnapshot,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";
import { SETTINGS_ENGLISH_MESSAGES, SETTINGS_SOURCE_MESSAGES } from "../system/services/i18n/catalog/settings.mjs";

const HOST = Object.freeze({ capabilityIds: [], connectivity: "unknown" });
const start = (preferences = {}, workspace = null) => createSurfaceState(HOST, preferences, workspace);

test("Central stays the default opening view", () => {
  const state = start();
  assert.equal(state.presentation, "central");
  assert.equal(state.sidebarMode, "auto");
  assert.equal(state.preferences[STARTUP_PRESENTATION_PREFERENCE_ID], "central");
});

test("the user can choose to open on the desktop", () => {
  const state = start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "desktop" });
  assert.equal(state.presentation, "desktop");
  assert.equal(state.sidebarMode, "collapsed");
});

test("'last used' reopens in the remembered presentation", () => {
  assert.equal(start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "last", [LAST_PRESENTATION_PREFERENCE_ID]: "desktop" }).presentation, "desktop");
  assert.equal(start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "last", [LAST_PRESENTATION_PREFERENCE_ID]: "central" }).presentation, "central");
  assert.equal(start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "last" }).presentation, "central");
});

test("invalid persisted values recover to the Central default", () => {
  const state = start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "kiosk", [LAST_PRESENTATION_PREFERENCE_ID]: "bogus" });
  assert.equal(state.presentation, "central");
  assert.equal(resolveStartupPresentation(recoverPreferenceSnapshot({ [STARTUP_PRESENTATION_PREFERENCE_ID]: 42 })), "central");
});

test("switching is remembered only when the user chose 'last used'", () => {
  let fixed = start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "central" });
  const fixedPreferences = fixed.preferences;
  fixed = reduceSurfaceState(fixed, { type: "workspace.presentation", value: "desktop" });
  assert.equal(fixed.presentation, "desktop");
  assert.equal(fixed.preferences, fixedPreferences, "a fixed choice never writes preferences on toggle");

  let remembering = start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "last" });
  remembering = reduceSurfaceState(remembering, { type: "workspace.presentation", value: "desktop" });
  assert.equal(remembering.preferences[LAST_PRESENTATION_PREFERENCE_ID], "desktop");
  assert.equal(start(remembering.preferences).presentation, "desktop", "a restart reopens where the user left");
  remembering = reduceSurfaceState(remembering, { type: "workspace.presentation", value: "central" });
  assert.equal(start(remembering.preferences).presentation, "central");
});

test("choosing 'last used' starts from the view in use right now", () => {
  let state = start();
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" });
  state = reduceSurfaceState(state, { type: "preference.set", preferenceId: STARTUP_PRESENTATION_PREFERENCE_ID, value: "last" });
  assert.equal(state.preferences[LAST_PRESENTATION_PREFERENCE_ID], "desktop");
  assert.equal(start(state.preferences).presentation, "desktop");
});

test("the startup choice never leaks into the workspace record", () => {
  let state = reduceSurfaceState(start({ [STARTUP_PRESENTATION_PREFERENCE_ID]: "last" }), { type: "app.launch", appId: "settings" });
  const record = createWorkspaceSnapshot(state);
  state = reduceSurfaceState(state, { type: "workspace.presentation", value: "desktop" });
  assert.deepEqual(createWorkspaceSnapshot(state), record);
  assert.equal(start(state.preferences, record).presentation, "desktop");
});

test("Settings shows the startup choice under Appearance and hides the internal record", () => {
  const startup = getPreferenceDefinition(STARTUP_PRESENTATION_PREFERENCE_ID);
  assert.equal(startup.sectionId, "appearance");
  assert.deepEqual(startup.options.map((option) => option.value), ["central", "desktop", "last"]);
  assert.equal(getPreferenceDefinition(LAST_PRESENTATION_PREFERENCE_ID).sectionId, "internal");
  for (const catalog of [SETTINGS_SOURCE_MESSAGES, SETTINGS_ENGLISH_MESSAGES]) {
    for (const key of ["label", "title", "description", "option.central", "option.desktop", "option.last",
      "option.central.description", "option.desktop.description", "option.last.description"]) {
      assert.equal(typeof catalog[`settings.preference.startup.${key}`], "string", key);
    }
  }
});
