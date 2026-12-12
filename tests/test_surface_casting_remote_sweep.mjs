import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  validateProductConnectorActionResult,
  validateProductConnectorSnapshot,
} from "../system/contracts/product-connector.mjs";

// Casting / remote-access sweep guard. The Surface has no screen
// casting/mirroring or remote-control port, preference or copy: the only
// remote surface is the discovery-only Product Connector in Settings,
// whose copy names OAuth consent, explicit grants and an attested
// Runtime, and grants no remote control. Its consumer must therefore
// never accept a lying result: a disable that resolves still-enabled
// (or an enable that resolves still-disabled, or a snapshot advertising
// remote actions) is an unconfirmed action with the previous state
// preserved, never a silent success, and a failed status re-read must
// not strand an enabled discovery with no way to turn it off. Local
// owner screen capture/recording (owner-media-controls, sem barreiras)
// is not casting: getDisplayMedia there feeds only a local canvas /
// MediaRecorder with no transport, and stays account-free.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const snapshot = (enabled = false) => ({
  available: true,
  enabled,
  presenceState: enabled ? "connecting" : "disabled",
  accountAuthenticated: true,
  requiresClientOAuthAndGrants: true,
  remoteActionsEnabled: false,
  mode: "discovery-only",
});

test("no casting, mirroring or remote-control port or API in Surface code", () => {
  const castingApi =
    /PresentationRequest|chromecast|miracast|airplay|screenShare|shareScreen|remoteDesktop|remoteControl|startCasting|castSession/i;
  const files = [
    ...walk(join(root, "system/surface/ui")),
    ...walk(join(root, "system/surface/workspace")),
  ].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));
  const offenders = files
    .filter((path) => castingApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
  // getDisplayMedia is local capture, not casting, and its only owner
  // is the sem-barreiras owner-media controls: no other Surface file
  // may capture the screen, and that owner carries no transport that
  // could send the capture anywhere.
  const captureOwners = files
    .filter((path) => /getDisplayMedia/.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(captureOwners, ["system/surface/ui/owner-media-controls.mjs"]);
  const ownerMedia = readFileSync(
    join(root, "system/surface/ui/owner-media-controls.mjs"),
    "utf8",
  );
  assert.doesNotMatch(
    ownerMedia,
    /fetch\(|WebSocket|RTCPeerConnection|sendBeacon|XMLHttpRequest/,
  );
});

test("connector action result must reach the requested end state", () => {
  assert.equal(
    validateProductConnectorActionResult(snapshot(true), true).enabled,
    true,
  );
  assert.equal(
    validateProductConnectorActionResult(snapshot(false), false).enabled,
    false,
  );
  // Stop that lies: disable resolves still enabled, and vice versa.
  assert.throws(() => validateProductConnectorActionResult(snapshot(true), false));
  assert.throws(() => validateProductConnectorActionResult(snapshot(false), true));
  // Forged remote actions and garbage presence never validate.
  assert.throws(() =>
    validateProductConnectorActionResult(
      { ...snapshot(true), remoteActionsEnabled: true },
      true,
    ),
  );
  assert.throws(() =>
    validateProductConnectorSnapshot({ ...snapshot(true), presenceState: "live" }),
  );
  assert.throws(() => validateProductConnectorActionResult(snapshot(true), "yes"));
});

test("settings consumer validates connector reads and preserves stop", () => {
  const settings = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  // Status re-reads are validated before they can paint presence/state
  // (the deadline owner from the settings hung-action rule stays inside).
  assert.match(
    settings,
    /validateProductConnectorSnapshot\(await runSettingsActionWithDeadline\(\s*\(\) => connectorPort\.status\(\),/,
  );
  // Configure results are judged against the requested end state.
  assert.match(
    settings,
    /validateProductConnectorActionResult\(\s*await runSettingsActionWithDeadline\(\s*\(\) => connectorPort\.configure\(requested\),[\s\S]{0,160}?requested,\s*\);/,
  );
  // A failed re-read keeps the last known snapshot so an enabled
  // discovery can still be turned off; it never nulls the state away.
  assert.doesNotMatch(settings, /connectorSnapshot = null;\s*\n\s*connectorReadFailed = true;/);
  // Configure invalidates any in-flight status re-read so a stale read
  // cannot repaint the pre-toggle state over the confirmed result.
  assert.match(
    settings,
    /const requested = !connectorSnapshot\.enabled;[\s\S]{0,200}?const ordinal = \+\+connectorOrdinal;/,
  );
});
