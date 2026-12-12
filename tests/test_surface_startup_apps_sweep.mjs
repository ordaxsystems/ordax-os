import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  resolveStartupPresentation,
  startupPresentationPreference,
} from "../system/services/preferences/workspace-presentation.mjs";

// Startup-apps sweep guard: the Surface has no autostart host port today,
// so it must not promise apps opening at login (list, disable toggle or
// "new app" notice) in copy, preferences or settings sections without
// that port. The only startup choice is which presentation opens first.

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
  const controls = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  const sections = [...controls.matchAll(/id: "([a-z-]+)", messageId: "settings\.section\./g)].map(
    (match) => match[1],
  );
  assert.ok(sections.length > 0);
  assert.ok(!sections.some((id) => /startup|autostart|login/.test(id)));
});
