import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { SETTINGS_SECTIONS } from "../system/services/surface/settings-sections.mjs";

// Gamepad navigation landed with its real owner
// (system/surface/ui/gamepad-navigation.mjs, wired in surface.mjs):
// standard-mapping D-pad/stick moves focus, A activates, B is Escape,
// and the connected device is named in a localized live region. What
// still must not appear is any *other* alternative-input promise
// (switch access, eye/head tracking, voice control) without its own
// host port, reachable focus and honest copy in every locale; and
// gamepad code must stay in its owner instead of spreading ad-hoc
// getGamepads polling across the Surface.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceCode = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));

const alternativeInput =
  /switchAccess|switch-access|eyeTrack|eye-track|gazeControl|headTrack|head-track|voiceControl|voice-control|alternativeInput|alternative-input/i;
const gamepadOwners = new Set([
  "system/surface/ui/gamepad-navigation.mjs",
  "system/surface/ui/surface.mjs",
]);

test("gamepad code stays in its owner; no other alternative-input port in Surface code", () => {
  const offenders = surfaceCode
    .filter((path) => {
      const relative = path.slice(root.length);
      const text = readFileSync(path, "utf8");
      if (alternativeInput.test(text)) return true;
      return /gamepad|getGamepads|joystick/i.test(text) && !gamepadOwners.has(relative);
    })
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
  // The owner is real, not a stub: standard mapping + named device.
  const owner = readFileSync(join(root, "system/surface/ui/gamepad-navigation.mjs"), "utf8");
  assert.match(owner, /getGamepads/);
  assert.match(owner, /gamepad\.connected/);
  assert.match(owner, /aria-live/);
});

test("settings sections name no alternative-input section", () => {
  // Sections live in their canonical owner module now; the Settings view
  // and the navigation search both render/index from it. The whole list.
  assert.deepEqual(
    SETTINGS_SECTIONS.map((section) => section.id).sort(),
    [
      "accessibility",
      "appearance",
      "audio",
      "backup",
      "devices",
      "display",
      "intelligence",
      "network",
      "notifications",
      "regional",
      "security",
    ],
  );
});

test("preference catalog and catalog copy promise no gamepad or alternative input", async () => {
  const { listPreferenceDefinitions } = await import(
    "../system/services/preferences/catalog.mjs"
  );
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) =>
      /gamepad|joystick|switch|gaze|eye|voice|dictation|input/i.test(id),
    ),
    [],
  );
  const promise =
    /joystick|switch access|eye.?track|rastreamento ocular|seguimiento ocular|gaze control|controle por voz|voice control|control por voz|sprachsteuerung|commande vocale|ditado por voz|voice dictation|alternative input|entrada alternativa|head.?track/i;
  const offenders = [];
  for (const path of walk(join(root, "system/services/i18n/catalog")).filter(
    (entry) => entry.endsWith(".mjs"),
  )) {
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (/gamepad|\bmanete\b|\bmanette\b|\bmando\b/i.test(line)
        && !/"gamepad\.(connected|disconnected)":/.test(line)) {
        offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
      if (promise.test(line)) {
        offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
