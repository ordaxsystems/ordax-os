import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  resolveStartupPresentation,
  startupPresentationPreference,
} from "../system/services/preferences/workspace-presentation.mjs";
import { SETTINGS_SECTIONS } from "../system/services/surface/settings-sections.mjs";

// Startup-apps sweep guard: the Surface has no autostart host port today,
// so it must not promise apps opening at login (list, disable toggle or
// "new app" notice) in copy, preferences or settings sections without
// that port. Owner routines (owner_routines.py, time-scheduled actions)
// are not autostart apps and do not back such a promise. The only
// startup choice is which presentation opens first. Settings sections
// are owned by system/services/surface/settings-sections.mjs.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const scanned = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
  ...walk(join(root, "system/services/preferences")),
  ...walk(join(root, "system/services/i18n/catalog")),
].filter((path) => /\.(mjs|tsx|ts)$/.test(path));

test("autostart apps are not promised without a host port", () => {
  const portExists =
    existsSync(join(root, "system/contracts/autostart.mjs")) ||
    existsSync(join(root, "system/contracts/startup-apps.mjs")) ||
    existsSync(join(root, "system/contracts/login-items.mjs"));
  if (portExists) return; // a real port may back real controls
  const promise =
    /autostart|auto-launch|launchAtLogin|openAtLogin|loginItems?|settings\.(startupApps|autostart)\.|apps?\.startup\.|abrir ao iniciar|iniciar com o sistema|open at login|start at login/i;
  const offenders = [];
  for (const path of scanned) {
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(path.slice(root.length));
    }
  }
  assert.deepEqual(offenders, []);
});

test("the only startup choice is the opening presentation", () => {
  assert.equal(startupPresentationPreference.id, "workspace.startup-presentation");
  assert.deepEqual(
    startupPresentationPreference.options.map((option) => option.value),
    ["central", "desktop", "last"],
  );
  assert.equal(resolveStartupPresentation({}), "central");
  assert.equal(
    resolveStartupPresentation({ "workspace.startup-presentation": "desktop" }),
    "desktop",
  );
  assert.equal(
    resolveStartupPresentation({
      "workspace.startup-presentation": "last",
      "workspace.last-presentation": "desktop",
    }),
    "desktop",
  );
  assert.throws(() => startupPresentationPreference.validate("some-app"));
});

test("no settings section is dedicated to startup apps", () => {
  // Sections live in their canonical owner module now; the Settings view
  // and the navigation search both render/index from it. The whole list.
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
  // The canonical section owner is what Settings renders: prove the
  // wiring, then check the real section ids.
  const controls = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  assert.match(
    controls,
    /import \{ SETTINGS_SECTIONS, isSettingsSection as validSettingsSection \} from "..\/..\/services\/surface\/settings-sections\.mjs";/,
  );
  assert.match(controls, /items: SETTINGS_SECTIONS\.map\(/);
  assert.ok(!sections.some((id) => /startup|autostart|login/.test(id)));
});
