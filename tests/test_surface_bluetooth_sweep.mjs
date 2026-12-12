import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Bluetooth sweep guard: Bluetooth pairing now exists, but only behind
// the owner port proven below — bluetooth-controls.mjs (injected port,
// honest unavailable reasons, scan disabled without a port) mounted by
// settings-overview-controls.mjs with `ownerPorts?.bluetooth ?? null`,
// composed in owner-direct.mjs against /__ordax/native/bluetooth, and
// served loopback-only by native_host_server.py from
// bluetooth_devices.py (real bluetoothctl/BlueZ calls, fail-soft named
// reasons). Labels live in the owner-accessibility-bluetooth catalogs
// (shared with accessibility-controls.mjs, which only consumes the
// accessibilityControls.* keys). The named UI/catalog files below are
// the only Surface/preference/catalog files allowed to mention
// Bluetooth; any other file promising pairing/connection controls
// without that port fails here. The
// hardware matrix still lists Bluetooth as not claimed for the MVP
// launch proof (physical proof pending), and a Bluetooth audio sink
// already paired on the host stays visible as a physical audio output.

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const surfaceFiles = [
  ...walk(join(root, "system/surface/ui")),
  ...walk(join(root, "system/surface/workspace")),
].filter((path) => /\.(mjs|tsx|ts|css)$/.test(path));

// The only files allowed to promise Bluetooth controls, because the
// owner port behind them is proven by the next test.
const BLUETOOTH_UI_FILES = new Set([
  "system/surface/ui/bluetooth-controls.mjs",
  "system/surface/ui/settings-overview-controls.mjs",
  // Shares the label catalog with the Bluetooth controls; proven below
  // to consume only accessibilityControls.* keys, never Bluetooth ones.
  "system/surface/ui/accessibility-controls.mjs",
  // Label catalogs for the port-backed controls (5 locales).
  "system/services/i18n/catalog/owner-accessibility-bluetooth.mjs",
  "system/services/i18n/catalog/owner-accessibility-bluetooth-locales.mjs",
]);

test("bluetooth owner port is real end to end", () => {
  // Host provider: real BlueZ client, bounded actions, named reasons.
  const provider = readFileSync(
    join(root, "system/surface/runtime/bluetooth_devices.py"),
    "utf8",
  );
  assert.match(provider, /BLUETOOTH_SCHEMA = "ordax\.bluetooth-devices\/1"/);
  assert.match(provider, /shutil\.which\("bluetoothctl"/);
  assert.match(
    provider,
    /ACTIONS = frozenset\(\{"pair", "trust", "connect", "disconnect", "remove", "untrust"\}\)/,
  );
  for (const reason of ["provider-missing", "no-controller", "host-unavailable"]) {
    assert.ok(provider.includes(`"${reason}"`), `provider lost reason ${reason}`);
  }

  // Host endpoint: read/scan/act served from that provider.
  const host = readFileSync(
    join(root, "system/surface/runtime/native_host_server.py"),
    "utf8",
  );
  assert.match(host, /BLUETOOTH_PATH = "\/__ordax\/native\/bluetooth"/);
  assert.match(host, /from bluetooth_devices import BluetoothError, BluetoothProvider/);
  assert.match(host, /provider\.read\(\)/);
  assert.match(host, /provider\.scan\(payload\.get\("seconds", 8\)\)/);
  assert.match(host, /provider\.act\(action, payload\.get\("address"\)\)/);

  // Composition: the owner port the UI consumes hits that endpoint.
  const composition = readFileSync(
    join(root, "system/composition/native/owner-direct.mjs"),
    "utf8",
  );
  assert.match(composition, /bluetooth: Object\.freeze\(\{/);
  assert.match(composition, /read: \(\) => ownerJson\(windowRef, "\/__ordax\/native\/bluetooth"\)/);
  assert.match(composition, /scan: \(\) => ownerJson\(windowRef, "\/__ordax\/native\/bluetooth", \{ action: "scan" \}\)/);
  assert.match(composition, /act: \(action, address\) => ownerJson\(windowRef, "\/__ordax\/native\/bluetooth", \{ action, address \}\)/);

  // Mount: no owner port means null, never a fake local implementation.
  const settings = readFileSync(
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    "utf8",
  );
  assert.match(settings, /port: ownerPorts\?\.bluetooth \?\? null,/);

  // Controls: without a port the section names the limitation and the
  // scan button stays disabled; unavailable hardware is named, not hidden.
  const controls = readFileSync(
    join(root, "system/surface/ui/bluetooth-controls.mjs"),
    "utf8",
  );
  assert.match(controls, /scanButton\.disabled = pending \|\| !port;/);
  // No port: the installed-only limitation is named via the catalog,
  // whose pt-BR source carries the exact copy and is the fallback.
  assert.match(controls, /translate\("bluetoothControls\.installedOnly"\)/);
  assert.match(
    controls,
    /import \{ OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES \} from "..\/..\/services\/i18n\/catalog\/owner-accessibility-bluetooth\.mjs";/,
  );
  const catalog = readFileSync(
    join(root, "system/services/i18n/catalog/owner-accessibility-bluetooth.mjs"),
    "utf8",
  );
  assert.match(
    catalog,
    /"bluetoothControls\.installedOnly": "Bluetooth disponível no OrdaX instalado no pendrive\.",/,
  );
  for (const reason of ["provider-missing", "no-controller", "host-unavailable"]) {
    assert.ok(controls.includes(`"${reason}"`), `controls lost reason ${reason}`);
  }
});

test("bluetooth controls are promised only in the named port-backed files", () => {
  const promise =
    /bluetooth|bluez|settings\.pairing\.|pairDevice|pairedDevices/i;
  const offenders = [];
  const scanned = [
    ...surfaceFiles,
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
  ].filter((path) => /\.(mjs|tsx|ts)$/.test(path));
  for (const path of scanned) {
    const relative = path.slice(root.length);
    if (BLUETOOTH_UI_FILES.has(relative)) continue;
    if (promise.test(readFileSync(path, "utf8"))) {
      offenders.push(relative);
    }
  }
  assert.deepEqual(offenders, []);
  // The shared-catalog consumer must not promise Bluetooth controls:
  // it may name the catalog, never a bluetoothControls.* key or mount.
  const accessibility = readFileSync(
    join(root, "system/surface/ui/accessibility-controls.mjs"),
    "utf8",
  );
  assert.doesNotMatch(accessibility, /bluetoothControls\.|mountBluetoothControls|pairDevice|pairedDevices/);
});

test("hardware matrix keeps bluetooth unclaimed for the MVP launch proof", () => {
  const matrix = JSON.parse(
    readFileSync(
      join(root, "docs/contracts/hardware-support-matrix.json"),
      "utf8",
    ),
  );
  const notClaimed = new Set(
    (matrix.not_claimed_for_mvp ?? []).map((item) => item.id),
  );
  assert.ok(notClaimed.has("bluetooth"));
});

test("bluetooth audio sinks stay visible as physical outputs", () => {
  const provider = readFileSync(
    join(root, "system/surface/runtime/audio_outputs.py"),
    "utf8",
  );
  assert.match(provider, /PHYSICAL_DEVICE_APIS = frozenset\(\{"alsa", "bluez5"\}\)/);
});
