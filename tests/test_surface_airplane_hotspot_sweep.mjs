import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Airplane-mode / hotspot sweep guard: the Surface has no airplane-mode
// or hotspot/tethering host port, preference, settings section or copy
// today. The network management port only knows status/scan/connect/
// disconnect/forget/reconnect for joining Wi-Fi networks; disconnecting
// from a network is not airplane mode (radios stay on) and must never be
// relabelled as such, and no copy may promise sharing the connection.
// A real airplane/hotspot flow may only land together with its host
// port, a named radio/sharing state, a named hotspot password and an
// honest control whose off state reaches the host.
//
// The one radio-adjacent surface that does exist is read-only: the
// network quick panel observes `linkState.rfkillBlocked`, a boolean the
// host broker publishes (contract-validated in network-management.mjs,
// exposed by native_host_server.py) and renders it as an alert telling
// the owner to check the physical Wi-Fi switch. That is an observation,
// not a toggle: there is no control that blocks/unblocks the radio, so
// it must never grow into an airplane-mode promise without a real port.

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

// The only file allowed to mention rfkill, and only as the read-only
// host observation proven below.
const RFKILL_OBSERVATION_FILE = "system/surface/ui/network-quick-panel.mjs";

test("no airplane-mode or hotspot port, API or control in Surface code", () => {
  const promiseApi =
    /airplane|flightMode|flight-mode|hotspot|tethering|setRadio|radioOff|shareConnection|internetSharing/i;
  const offenders = surfaceCode
    .filter((path) => promiseApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  assert.deepEqual(offenders, []);
});

test("rfkill appears only as the named read-only host observation", () => {
  const offenders = surfaceCode
    .filter((path) => /rfkill/i.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .filter((path) => path !== RFKILL_OBSERVATION_FILE);
  assert.deepEqual(offenders, []);

  // Every rfkill line in the allowed file must be part of the alert
  // rendering; a button, action or port call naming rfkill fails here.
  const allowedLine =
    /linkState\?\.rfkillBlocked|const rfkill = node\(|t\("network\.quick\.rfkillBlocked"\)|rfkill\.dataset\.observation = "rfkill-blocked"|rfkill\.setAttribute\("role", "alert"\)|content\.append\(rfkill\)/;
  const panel = readFileSync(join(root, RFKILL_OBSERVATION_FILE), "utf8");
  const rfkillLines = panel
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => /rfkill/i.test(line));
  assert.ok(rfkillLines.length > 0, "rfkill observation vanished; drop the allowlist");
  assert.deepEqual(
    rfkillLines.filter((line) => !allowedLine.test(line)),
    [],
  );
});

test("rfkill observation is backed by the host, not invented by the UI", () => {
  const contract = readFileSync(
    join(root, "system/contracts/network-management.mjs"),
    "utf8",
  );
  // Contract validates the boolean before the UI ever sees it.
  assert.match(contract, /const rfkillBlocked = value\.rfkillBlocked \?\? false;/);
  assert.match(contract, /typeof rfkillBlocked !== "boolean"/);

  const host = readFileSync(
    join(root, "system/surface/runtime/native_host_server.py"),
    "utf8",
  );
  // Host exposes only the broker-published blocked/clear state.
  assert.match(host, /"rfkillBlocked": fields\.get\("rfkill"\) == "blocked"/);
});

test("network management port knows no radio or sharing action", () => {
  const contract = readFileSync(
    join(root, "system/contracts/network-management.mjs"),
    "utf8",
  );
  const methods = contract.match(
    /for \(const method of \[([^\]]+)\]\)/,
  )?.[1];
  assert.ok(methods, "network management method list not found");
  assert.deepEqual(
    [...methods.matchAll(/"([^"]+)"/g)].map((match) => match[1]),
    ["status", "scan", "connect", "disconnect", "forget", "reconnect"],
  );
});

test("preference catalog and catalog copy promise no airplane or hotspot", async () => {
  const { listPreferenceDefinitions } = await import(
    "../system/services/preferences/catalog.mjs"
  );
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) => /airplane|flight|hotspot|tether|radio/i.test(id)),
    [],
  );
  const promise =
    /airplane mode|flight mode|modo avi[aã]o|modo voo|modo avi[oó]n|flugmodus|mode avion|hotspot|tethering|compartilhar (a )?(internet|conex[aã]o|wi-?fi)|compartir (internet|conexi[oó]n)|share (your )?(internet|connection|wi-?fi)|point d'acc[eè]s (mobile|wi-?fi)|mobiler hotspot/i;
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
