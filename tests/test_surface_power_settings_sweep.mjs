import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { validatePowerActionsSnapshot } from "../system/contracts/power-actions.mjs";
import { listPreferenceDefinitions } from "../system/services/preferences/catalog.mjs";
import { SETTINGS_SECTIONS } from "../system/services/surface/settings-sections.mjs";

// Power-settings sweep guard: suspend/hibernate are real power ACTIONS
// now, but only capability-gated (the host advertises them in
// supportedActions; without the capability they never render). There is
// still no screen-off/energy-saver/idle host port and the hardware matrix
// lists suspend-resume as not claimed for the MVP, so the Surface must
// not promise those SETTINGS in copy, preferences or settings sections
// without that port. The fictional journey examples (descriptive only,
// no authority) are out of scope.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

test("power actions are the known capability-gated set, unknown ones rejected", () => {
  assert.deepEqual(
    validatePowerActionsSnapshot({ supportedActions: ["restart", "shutdown"] })
      .supportedActions,
    ["restart", "shutdown"],
  );
  assert.deepEqual(
    validatePowerActionsSnapshot({ supportedActions: ["suspend", "hibernate"] })
      .supportedActions,
    ["suspend", "hibernate"],
  );
  for (const action of ["sleep", "screen-off"]) {
    assert.throws(
      () => validatePowerActionsSnapshot({ supportedActions: [action] }),
      TypeError,
      action,
    );
  }
});

test("screen-off/saver/idle settings are not promised without a port", () => {
  const promise =
    /settings\.power\.|suspendAfter|screenOff|displayOff|powerSaver|batterySaver|idleTimeout|autoSuspend|autoLock|apagar a tela|economia de energia|energy saver|power saving|turn off the screen|économie d.énergie|Energiespar|ahorro de energía/i;
  const offenders = [];
  const scanned = [
    ...walk(join(root, "system/surface/ui")),
    ...walk(join(root, "system/surface/workspace")),
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
  ].filter(
    (path) =>
      /\.(mjs|tsx|ts)$/.test(path) &&
      !path.includes(`${join("surface", "ui", "journeys")}`) &&
      !/meridian[^/]*\.mjs$/.test(path),
  );
  for (const path of scanned) {
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(path.slice(root.length));
    }
  }
  assert.deepEqual(offenders, []);
  // The suspend/hibernate actions that do exist render only when the
  // host advertises the capability in supportedActions.
  const controls = readFileSync(
    join(root, "system/surface/ui/power-controls.mjs"),
    "utf8",
  );
  assert.match(controls, /ACTIONS\.filter\(\(item\) => isPowerActionSupported\(snapshot, item\.id\)\)/);
});

test("no power preference and no power settings section exist", () => {
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) => /power|battery|suspend|sleep|idle|screen/i.test(id)),
    [],
  );
  // Sections live in their canonical owner module now; the Settings view
  // and the navigation search both render/index from it.
  const sections = SETTINGS_SECTIONS.map((section) => section.id);
  assert.deepEqual(sections, [
    "appearance",
    "display",
    "audio",
    "network",
    "devices",
    "notifications",
    "security",
    "backup",
    "regional",
    "accessibility",
    "intelligence",
  ]);
});

test("hardware matrix keeps suspend-resume unclaimed for the MVP", () => {
  const matrix = JSON.parse(
    readFileSync(
      join(root, "docs/contracts/hardware-support-matrix.json"),
      "utf8",
    ),
  );
  const notClaimed = new Set(
    (matrix.not_claimed_for_mvp ?? []).map((item) => item.id),
  );
  assert.ok(notClaimed.has("suspend-resume"));
});
