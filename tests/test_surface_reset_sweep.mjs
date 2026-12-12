import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { validatePowerActionsSnapshot } from "../system/contracts/power-actions.mjs";
import { validateRecoveryStatusSnapshot } from "../system/contracts/recovery-status.mjs";
import { listPreferenceDefinitions } from "../system/services/preferences/catalog.mjs";

// Reset sweep guard: the Surface has no factory-reset / erase-all host port
// today. The storage architecture keeps full user-data erasure behind an
// explicit, separate factory-reset path that does not exist yet, and the
// recovery section is local-read-only observation. The Surface must not
// promise a reset/erase control, a reset-settings action or a restore
// button without that port. Adjacent destructive actions that do exist
// (close account, remove credential, clear memory, forget network) name
// their own scope and are covered by their own sweeps.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

test("reset/erase controls are not promised without a host port", () => {
  const portExists = [
    "factory-reset.mjs",
    "device-reset.mjs",
    "reset.mjs",
    "erase.mjs",
    "data-erasure.mjs",
  ].some((name) => existsSync(join(root, "system/contracts", name)));
  if (portExists) return; // a real port may back real controls
  const promise =
    /factoryReset|factory-reset|resetDevice|resetSettings|resetPreferences|eraseAll|wipeDevice|settings\.reset\.|system\.reset\.|redefinir|apagar tudo|erase all|réinitialis|werkseinstellung|restablecer de fábrica/i;
  const offenders = [];
  const scanned = [
    ...walk(join(root, "system/surface/ui")),
    ...walk(join(root, "system/surface/workspace")),
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
  ].filter((path) => /\.(mjs|tsx|ts)$/.test(path));
  for (const path of scanned) {
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(path.slice(root.length));
    }
  }
  assert.deepEqual(offenders, []);
});

test("storage contract keeps erasure explicit and recovery read-only", () => {
  const storage = JSON.parse(
    readFileSync(join(root, "docs/contracts/storage-architecture.json"), "utf8"),
  );
  assert.ok(
    storage.principles.includes(
      "full-user-data-erasure-requires-an-explicit-factory-reset-path",
    ),
  );
  assert.equal(
    storage.profiles["native-disk"].recovery["factory-reset"],
    "explicit-separate-action-that-may-erase-user-state",
  );
  assert.equal(
    storage.profiles["native-disk"].recovery["repair-reinstall-default"],
    "replace-system-deployment-preserve-user-home-and-user-owned-data",
  );
  // Power actions cannot smuggle a reset in as a known action.
  assert.throws(
    () => validatePowerActionsSnapshot({ supportedActions: ["factory-reset"] }),
    /Unsupported power action/,
  );
  assert.throws(
    () => validatePowerActionsSnapshot({ supportedActions: ["erase"] }),
    /Unsupported power action/,
  );
  // Recovery status is observation only: no automatic mutation, ever.
  const snapshot = validateRecoveryStatusSnapshot({
    layout: "portable-v2",
    bootSlot: "current",
    recoveryEntryStatus: "verified",
    transactionPresent: false,
    runningSourceSha: null,
    currentSha: null,
    knownGoodSha: null,
    candidateSha: null,
    policy: "local-read-only",
    automaticNetwork: false,
    automaticMutation: false,
  });
  assert.equal(snapshot.policy, "local-read-only");
  assert.throws(
    () =>
      validateRecoveryStatusSnapshot({
        ...snapshot,
        automaticMutation: true,
      }),
    /must not claim automatic/,
  );
});

test("settings and preferences expose no reset section or preference", () => {
  const settings = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  const sections = [...settings.matchAll(/\{ id: "([a-z-]+)", messageId: "settings\.section\./g)]
    .map((match) => match[1]);
  assert.deepEqual(sections, [
    "appearance",
    "audio",
    "display",
    "accessibility",
    "regional",
    "network",
    "intelligence",
    "security",
    "notifications",
  ]);
  const preferences = listPreferenceDefinitions().map((entry) => entry.id);
  assert.equal(preferences.length, 12);
  assert.ok(preferences.every((id) => !/reset|erase|factory/.test(id)));
  // The recovery section only refreshes the read; it offers no restore,
  // rollback or reset action of its own.
  const system = readFileSync(
    join(root, "system/surface/ui/system-overview-controls.mjs"),
    "utf8",
  );
  assert.match(system, /data-system-recovery-refresh|systemRecoveryRefresh/);
  assert.doesNotMatch(
    system,
    /data-system-recovery-(reset|restore|rollback|erase)/,
  );
  // The fictional recovery journey stays labeled as a demonstration with
  // no device operation, in the banner every journey dialog carries.
  const mount = readFileSync(
    join(root, "system/surface/ui/journeys/settings-mount.mjs"),
    "utf8",
  );
  assert.match(mount, /meridian\.text\.0653/);
  assert.match(mount, /meridian\.text\.0652/);
});
