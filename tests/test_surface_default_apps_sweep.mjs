import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { createFileOpenRegistry } from "../system/services/files/file-open-registry.mjs";
import { SETTINGS_SECTIONS } from "../system/services/surface/settings-sections.mjs";

// Default-apps sweep: file association is a dormant contract
// (ordax.file-association-manifest/1 + file-open registry) with no Surface
// consumer, no settings section, no preference and no copy promising a
// default app or an open-with choice. Nothing can open in the wrong app,
// revert a chosen default, or leave a type ownerless without saying so,
// because no opening path claims otherwise. This trap keeps that honest:
// wiring a real default/open-with flow must land with its port, section
// and copy together, not as a promise first.

const manifest = (appId, extensions) => ({
  schema: "ordax.file-association-manifest/1",
  appId,
  appVersion: "0.1.0",
  authority: "none",
  role: "viewer",
  extensions,
});

function* walk(root) {
  for (const entry of readdirSync(root)) {
    const path = join(root, entry);
    if (statSync(path).isDirectory()) yield* walk(path);
    else yield path;
  }
}

const PROMISE = /default[-_ ]apps?\b|open[- ]with|abrir com|aplicativos? padr/i;

test("registry states are honest: ready, handler-unavailable, unsupported", () => {
  const registry = createFileOpenRegistry({
    manifests: [manifest("image-viewer", ["png"]), manifest("pdf-viewer", ["pdf"])],
    isAppAvailable: (appId) => appId === "image-viewer",
  });
  assert.equal(registry.resolve("/Imagens/foto.PNG").state, "ready");
  assert.equal(registry.resolve("/Docs/manual.pdf").state, "handler-unavailable");
  const ownerless = registry.resolve("/Docs/arquivo.zip");
  assert.equal(ownerless.state, "unsupported");
  assert.equal(ownerless.appId, null);
  assert.equal(registry.resolve("/Docs/sem-extensao").state, "unsupported");
});

test("two apps claiming one extension fail closed, never silently pick one", () => {
  assert.throws(
    () => createFileOpenRegistry({
      manifests: [manifest("image-viewer", ["png"]), manifest("other-viewer", ["png"])],
    }),
    /File association conflict for \.png/,
  );
});

test("no Surface promise of default app or open-with without a wired flow", () => {
  const roots = [
    "system/surface/ui",
    "system/surface/workspace",
    "system/services/i18n/catalog",
  ];
  const offenders = [];
  for (const root of roots) {
    for (const path of walk(root)) {
      if (!/\.(mjs|js|tsx|ts|json)$/.test(path)) continue;
      const text = readFileSync(path, "utf8");
      if (PROMISE.test(text) || text.includes("file-open-registry")) {
        offenders.push(path);
      }
    }
  }
  assert.deepEqual(offenders, []);
});

test("settings sections and preferences carry no default-app choice", () => {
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
  assert.ok(
    !sections.some((id) => /(^|-)apps?(-|$)|default|files?/.test(id)),
    sections.join(","),
  );
  for (const path of walk("system/services/preferences")) {
    if (!path.endsWith(".mjs")) continue;
    assert.ok(!PROMISE.test(readFileSync(path, "utf8")), path);
  }
});
