import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// Screenshot/screen-recording sweep guard: screen capture has exactly
// one integrated owner, owner-media-controls, which calls the real
// getDisplayMedia port and reports unavailable/cancelled/empty
// honestly instead of promising a saved destination. aura-content
// uses MediaRecorder only for the voice conversation microphone.
// Outside those owners nothing calls a capture API, binds a capture
// shortcut, or promises capture; the remaining "screenshots" in the
// tree are Store preview layouts, labeled as an illustrative preview
// that is not a capture of the published app.
// Screenshot capability itself is owned by the runtime repository
// (repository-ownership contract), not by this Surface. A real capture
// flow may only land together with its port, a visible notice, a named
// save destination and an honest shortcut.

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
].filter((path) => /\.(mjs|tsx|ts|js)$/.test(path));

test("screen capture stays with its one real owner and honest states", () => {
  const captureApi =
    /getDisplayMedia|MediaRecorder|captureStream|html2canvas|PrintScreen|screenRecord|screen-record|takeScreenshot|captureScreen|settings\.(screenshot|screen-record)\./i;
  const offenders = surfaceFiles
    .filter((path) => captureApi.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .sort();
  assert.deepEqual(offenders, [
    "system/surface/ui/owner-media-controls.mjs",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
  ]);
  // The capture owner checks the port first and names every end state.
  const media = readFileSync(
    join(root, "system/surface/ui/owner-media-controls.mjs"), "utf8");
  assert.match(media, /if \(!media\?\.getDisplayMedia\)/);
  for (const id of ["media.screenshotUnavailable", "media.screenshotCancelled",
                    "media.screenshotEmpty", "media.screenshotReady"]) {
    assert.ok(media.includes(id), `capture owner reports ${id}`);
  }
  // The word "screenshots" only names Store preview layouts.
  const screenshotFiles = surfaceFiles
    .filter((path) => /screenshot/i.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .sort();
  assert.deepEqual(screenshotFiles, [
    "system/surface/ui/owner-media-controls.mjs",
    "system/surface/workspace/components/store/presentation/app.js",
    "system/surface/workspace/components/store/presentation/preview-data.js",
  ]);
  // That preview is labeled illustrative, never a real capture.
  const storeApp = readFileSync(
    join(root, "system/surface/workspace/components/store/presentation/app.js"),
    "utf8",
  );
  assert.match(
    storeApp,
    /Prévia ilustrativa de layout\. Não é uma captura do aplicativo publicado\./,
  );
  assert.match(storeApp, /Ilustração da interface de/);
});

test("capture copy only in the media catalog; no capture section or preference", () => {
  const promise =
    /captura de tela|capturar (a )?tela|grava\w* (de |a )?tela|screen[- ]?record|screenshot|print ?screen/i;
  const catalogFiles = walk(join(root, "system/services/i18n")).filter(
    (path) => /\.mjs$/.test(path),
  );
  const offenders = catalogFiles
    .filter((path) => promise.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length))
    .sort();
  // Capture copy lives only with the media owner catalog, in every
  // locale, including the honest unavailable state.
  assert.deepEqual(offenders, [
    "system/services/i18n/catalog/owner-terminal-media-locales.mjs",
    "system/services/i18n/catalog/owner-terminal-media.mjs",
  ]);
  // Settings mounts exactly the nine known sections; none is capture.
  const settings = readFileSync(
    join(root, "system/services/surface/settings-sections.mjs"),
    "utf8",
  );
  const sectionIds = [...settings.matchAll(/\{ id: "([a-z-]+)", messageId: "settings\.section\./g)].map(
    (match) => match[1],
  );
  assert.deepEqual(sectionIds, [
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
  // No screenshot/screen-recording preference exists (memory
  // auto-capture is a different, already-swept owner).
  const preferenceFiles = walk(join(root, "system/services/preferences")).filter(
    (path) => /\.mjs$/.test(path),
  );
  const preferenceOffenders = preferenceFiles
    .filter((path) =>
      /screenshot|screen[- ]?record/i.test(readFileSync(path, "utf8")),
    )
    .map((path) => path.slice(root.length));
  assert.deepEqual(preferenceOffenders, []);
});

test("screenshot capability stays owned by the runtime, not the Surface", () => {
  const contract = JSON.parse(
    readFileSync(join(root, "docs/contracts/repository-ownership.json"), "utf8"),
  );
  assert.ok(
    contract.repositories.runtime.owns.includes(
      "filesystem-process-input-screenshot-app-launch",
    ),
  );
  assert.ok(
    !contract.repositories.platform.owns.some((item) =>
      /screenshot|screen-record/.test(item),
    ),
  );
});
