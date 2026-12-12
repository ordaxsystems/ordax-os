import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  chooseSpatialCandidate,
  createGamepadIntentState,
  readGamepadActions,
} from "../system/surface/ui/gamepad-navigation.mjs";
import {
  SIDEBAR_ENGLISH_MESSAGES,
  SIDEBAR_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/sidebar.mjs";
import {
  SURFACE_CORE_FRENCH_MESSAGES,
  SURFACE_CORE_GERMAN_MESSAGES,
  SURFACE_CORE_SPANISH_MESSAGES,
} from "../system/services/i18n/catalog/core-locales.mjs";

function pad(pressedIndexes = [], axes = [0, 0]) {
  const buttons = Array.from({ length: 17 }, (_, index) => ({
    pressed: pressedIndexes.includes(index),
    value: pressedIndexes.includes(index) ? 1 : 0,
  }));
  return { connected: true, index: 0, id: "Fake Pad", buttons, axes };
}

test("standard mapping: D-pad, A/B and LB/RB are edge-triggered", () => {
  const state = createGamepadIntentState();
  assert.deepEqual(readGamepadActions(pad([15]), state, 0), ["right"]);
  assert.deepEqual(readGamepadActions(pad([15]), state, 50), []);
  assert.deepEqual(readGamepadActions(pad([]), state, 100), []);
  assert.deepEqual(readGamepadActions(pad([0]), state, 150), ["activate"]);
  assert.deepEqual(readGamepadActions(pad([0]), state, 200), []);
  assert.deepEqual(readGamepadActions(pad([1]), state, 250), ["back"]);
  assert.deepEqual(readGamepadActions(pad([5]), state, 300), ["next"]);
  assert.deepEqual(readGamepadActions(pad([4]), state, 350), ["previous"]);
});

test("held direction repeats after the delay, stick respects the deadzone", () => {
  const state = createGamepadIntentState();
  assert.deepEqual(readGamepadActions(pad([13]), state, 0), ["down"]);
  assert.deepEqual(readGamepadActions(pad([13]), state, 399), []);
  assert.deepEqual(readGamepadActions(pad([13]), state, 400), ["down"]);
  assert.deepEqual(readGamepadActions(pad([13]), state, 500), []);
  assert.deepEqual(readGamepadActions(pad([13]), state, 530), ["down"]);
  // Stick inside the deadzone is drift, not intent; past it the
  // dominant axis wins and a direction change fires immediately.
  assert.deepEqual(readGamepadActions(pad([], [0.3, 0.2]), state, 600), []);
  assert.deepEqual(readGamepadActions(pad([], [0.9, 0.4]), state, 650), ["right"]);
  assert.deepEqual(readGamepadActions(pad([], [0, -0.9]), state, 700), ["up"]);
  // Disconnect clears held state so a reconnect cannot replay A.
  assert.deepEqual(
    readGamepadActions({ connected: false, buttons: [], axes: [] }, state, 750),
    [],
  );
  assert.deepEqual(readGamepadActions(pad([0]), state, 800), ["activate"]);
});

test("spatial choice moves row/column-wise and never backwards", () => {
  const current = { left: 100, top: 100, width: 50, height: 50 };
  const candidates = [
    { id: "right-near", rect: { left: 160, top: 100, width: 50, height: 50 } },
    { id: "right-diagonal", rect: { left: 160, top: 300, width: 50, height: 50 } },
    { id: "left", rect: { left: 0, top: 100, width: 50, height: 50 } },
    { id: "below", rect: { left: 100, top: 160, width: 50, height: 50 } },
    { id: "zero-size", rect: { left: 160, top: 100, width: 0, height: 0 } },
  ];
  assert.equal(chooseSpatialCandidate(current, candidates, "right"), "right-near");
  assert.equal(chooseSpatialCandidate(current, candidates, "down"), "below");
  assert.equal(chooseSpatialCandidate(current, candidates, "left"), "left");
  assert.equal(chooseSpatialCandidate(current, candidates, "up"), null);
  assert.equal(chooseSpatialCandidate(current, candidates, "sideways"), null);
});

test("connected device is named in every locale and wiring is mounted", () => {
  for (const messages of [
    SIDEBAR_SOURCE_MESSAGES,
    SIDEBAR_ENGLISH_MESSAGES,
    SURFACE_CORE_SPANISH_MESSAGES,
    SURFACE_CORE_GERMAN_MESSAGES,
    SURFACE_CORE_FRENCH_MESSAGES,
  ]) {
    assert.match(messages["gamepad.connected"], /\{name\}/);
    assert.match(messages["gamepad.disconnected"], /\{name\}/);
  }
  const surface = readFileSync(
    new URL("../system/surface/ui/surface.mjs", import.meta.url),
    "utf8",
  );
  assert.match(surface, /mountGamepadNavigation\(root/);
  assert.match(surface, /gamepadNavigation\.destroy\(\)/);
  const owner = readFileSync(
    new URL("../system/surface/ui/gamepad-navigation.mjs", import.meta.url),
    "utf8",
  );
  // Arrow keys go to existing handlers first; spatial is the fallback.
  assert.match(owner, /Arrow\$\{/);
  assert.match(owner, /defaultPrevented/);
  assert.match(owner, /moveSpatial\(action\)/);
});
