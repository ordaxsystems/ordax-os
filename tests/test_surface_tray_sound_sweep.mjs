import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Tray-sound sweep guard: the system tray has no sound item and no
// sound quick panel today. Its quick panels are network, battery and
// date/time only, and the audio-outputs host port is consumed only by
// Settings and the notebook volume keys, where volume/mute are named
// and read back. No tray
// copy, preference or control may promise tray volume/mute state
// (which could then lie, disappear or freeze) until a real tray
// owner lands together with a deadline-bounded read, a fresh open
// panel and a named muted state.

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

test("quick panels are network, battery and date/time only, no sound tray", () => {
  const panelIds = new Set();
  const traySound = [];
  for (const path of surfaceCode) {
    const source = readFileSync(path, "utf8");
    for (const match of source.matchAll(
      /data-quick-panel(?:-toggle)?="([^"]+)"/g,
    )) {
      panelIds.add(match[1]);
    }
    if (
      /(?:tray|quick-panel)/.test(path.slice(root.length)) &&
      /audio|sound|volume|mute|speaker/i.test(source)
    ) {
      traySound.push(path.slice(root.length));
    }
    if (/data-(?:audio|sound|volume|speaker)-tray/.test(source)) {
      traySound.push(path.slice(root.length));
    }
  }
  assert.deepEqual([...panelIds].sort(), ["battery", "datetime", "network"]);
  assert.deepEqual(traySound, []);
});

test("audio-outputs port is consumed by Settings and volume keys, never the tray", () => {
  const consumers = surfaceCode
    .filter((path) =>
      /mountAudioOutputControls|mountAudioVolumeKeys|audioOutputs/.test(readFileSync(path, "utf8")),
    )
    .map((path) => path.slice(root.length))
    .sort();
  assert.deepEqual(consumers, [
    "system/surface/ui/audio-output-controls.mjs",
    "system/surface/ui/audio-volume-keys.mjs",
    "system/surface/ui/settings-overview-controls.mjs",
    "system/surface/workspace/components/central/settings.tsx",
  ]);
});

test("preferences and quick-panel copy promise no tray sound", async () => {
  const { listPreferenceDefinitions } = await import(
    "../system/services/preferences/catalog.mjs"
  );
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.deepEqual(
    ids.filter((id) => /audio|sound|volume|mute|speaker/i.test(id)),
    [],
  );
  const offenders = [];
  for (const path of walk(join(root, "system/services/i18n")).filter((entry) =>
    entry.endsWith(".mjs"),
  )) {
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (
        /"shell\.(?:quick|[^"]*\.quickOpen)[^"]*"/.test(line) &&
        /audio|sound|volume|mute|speaker|som|sonido|ton|son\b/i.test(line)
      ) {
        offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
