import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// The tray shows the volume beside the clock (owner request, 2026-12-27).
// One module owns it: deadline-bounded host reads, a fresh read whenever the
// panel opens and a named muted state. No other tray code may show sound.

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

test("quick panels are network, audio, battery and date/time, with one sound owner", () => {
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
  assert.deepEqual([...panelIds].sort(), ["audio", "battery", "datetime", "network"]);
  assert.deepEqual(traySound, ["system/surface/ui/audio-quick-panel.mjs"]);
  const owner = readFileSync(join(root, "system/surface/ui/audio-quick-panel.mjs"), "utf8");
  assert.match(owner, /runSettingsActionWithDeadline/);
  assert.match(owner, /addEventListener\("ordax:quick-panel-open", refresh\)/);
  assert.match(owner, /shell\.quick\.audioMuted/);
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

test("no preference promises sound, and only the audio panel names it", async () => {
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
        !/"shell\.(?:audio\.quickOpen|quick\.audio[A-Z]?[A-Za-z]*)"/.test(line) &&
        /audio|sound|volume|mute|speaker|som|sonido|ton|son\b/i.test(line)
      ) {
        offenders.push(`${path.slice(root.length)}: ${line.trim()}`);
      }
    }
  }
  assert.deepEqual(offenders, []);
});
