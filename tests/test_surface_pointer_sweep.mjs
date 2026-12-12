import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Pointer sweep guard: the Surface has no pointer host port today, so it
// must not promise pointer settings (speed, primary button, touchpad) in
// copy, preferences or settings sections without that port, must never
// hide the cursor, and window dragging stays primary-button with cancel.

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

test("no Surface style hides the pointer", () => {
  const hidden = [];
  for (const path of surfaceFiles) {
    const text = readFileSync(path, "utf8");
    if (/cursor\s*:\s*none/.test(text) || text.includes("cursor-none")) {
      hidden.push(path.slice(root.length));
    }
  }
  assert.deepEqual(hidden, []);
});

test("pointer settings are not promised without a host port", () => {
  const portExists =
    existsSync(join(root, "system/contracts/pointer-input.mjs")) ||
    existsSync(join(root, "system/contracts/pointer.mjs")) ||
    existsSync(join(root, "system/contracts/mouse.mjs"));
  if (portExists) return; // a real port may back real controls
  const promise = /settings\.(pointer|mouse|touchpad)\.|pointerSpeed|mouseSpeed|primaryButton|naturalScroll/;
  const offenders = [];
  const scanned = [
    ...surfaceFiles,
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

test("window drag is primary-button only and cancels cleanly", () => {
  const surface = readFileSync(
    join(root, "system/surface/ui/surface.mjs"),
    "utf8",
  );
  assert.match(surface, /event\.button !== 0/);
  assert.match(surface, /onPointerCancel/);
  assert.match(surface, /releasePointerCapture/);
});
