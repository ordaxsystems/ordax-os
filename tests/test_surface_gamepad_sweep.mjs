import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Gamepad / alternative-input sweep guard: the Surface has no gamepad,
// switch-access, eye/head-tracking or voice-control host port,
// preference, settings section or copy today. The real input owners are
// keyboard, pointer and touch (focus, shortcuts and drag are swept
// separately), and voice entry is disabled and named unavailable, never
// promised. A real gamepad or alternative-input flow may only land
// together with its host port, a named connected device, focus that a
// controller can actually reach and move, and honest copy in every
// locale; inventing a provider here would be a new feature in the
// wrong owner (host input).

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
  /gamepad|getGamepads|joystick|switchAccess|switch-access|eyeTrack|eye-track|gazeControl|headTrack|head-track|voiceControl|voice-control|alternativeInput|alternative-input/i;

test("no gamepad or alternative-input port, API or control in Surface code", () => {
  const offenders = surfaceCode
    .filter((path) => alternativeInput.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
});

test("settings sections name no gamepad or alternative-input section", () => {
  // The section list may live in the settings owner or in a dedicated
  // sections module; either way the ids are the same nine.
  const candidates = [
    "system/surface/ui/settings-sections.mjs",
    "system/surface/ui/settings-overview-controls.mjs",
  ]
    .map((path) => join(root, path))
    .filter((path) => existsSync(path));
  assert.ok(candidates.length > 0, "settings section owner not found");
  const ids = new Set();
  for (const path of candidates) {
    for (const match of readFileSync(path, "utf8").matchAll(
      /\{\s*id:\s*"([a-z-]+)",\s*messageId:\s*"settings\.section\./g,
    )) {
      ids.add(match[1]);
    }
  }
  assert.deepEqual(
    [...ids].sort(),
    [
      "accessibility",
      "appearance",
      "audio",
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
    /gamepad|joystick|manete|manette|game controller|controlador de jogo|mando de juego|switch access|eye.?track|rastreamento ocular|seguimiento ocular|gaze control|controle por voz|voice control|control por voz|sprachsteuerung|commande vocale|ditado por voz|voice dictation|alternative input|entrada alternativa|head.?track/i;
  const offenders = [];
  for (const path of walk(join(root, "system/services/i18n/catalog")).filter(
    (entry) => entry.endsWith(".mjs"),
  )) {
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (promise.test(line)) {
        offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
