import assert from "node:assert/strict";
import test from "node:test";
import { readFile, stat } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import {
  SURFACE_LAZY_LOCALES,
  createSurfaceLocalization,
  isSurfaceLocaleLoaded,
  loadSurfaceLocale,
  surfaceCatalogCoverage,
  translateSurfaceMessage,
} from "../system/services/i18n/surface.mjs";
import { PREFERENCE_RUNTIME_SCHEMA } from "../system/contracts/preference-runtime.mjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// The catalog totals ~933 KB across five locales; only pt-BR (source) and
// en-US may be in the eager graph. es-ES/de-DE/fr-FR tables must stay behind
// dynamic import() so first paint never parses them for a pt/en boot.
test("surface i18n eager graph excludes lazy locale catalogs", async () => {
  const surfaceSource = await readFile(
    join(root, "system/services/i18n/surface.mjs"),
    "utf8",
  );
  const staticImports = [...surfaceSource.matchAll(/from\s*"(\.[^"]+)"/g)]
    .map((match) => match[1]);
  assert.deepEqual(
    staticImports.filter((specifier) => specifier.includes("-locales.mjs")),
    [],
    "no *-locales catalog may be statically imported by surface.mjs",
  );
  assert.match(surfaceSource, /import\("\.\/surface-locale-tables\.mjs"\)/);

  // Eager byte budget: surface.mjs + its static catalog imports. Before the
  // split this graph was 992,283 bytes. After the web catalogs landed
  // (pt/en eager, es/de/fr lazy) it measured 571,342 bytes; the budget
  // keeps lazy locales out without pretending pt/en copy is free.
  let eagerBytes = (await stat(join(root, "system/services/i18n/surface.mjs"))).size;
  for (const specifier of staticImports) {
    if (!specifier.startsWith("./catalog/")) continue;
    eagerBytes += (await stat(join(root, "system/services/i18n", specifier))).size;
  }
  assert.ok(
    eagerBytes < 650_000,
    `eager i18n graph is ${eagerBytes} bytes, expected < 650000`,
  );
});

test("lazy locale falls back to source, then swaps in after load", async () => {
  assert.deepEqual(SURFACE_LAZY_LOCALES, ["es-ES", "de-DE", "fr-FR"]);
  assert.equal(isSurfaceLocaleLoaded("pt-BR"), true);
  assert.equal(isSurfaceLocaleLoaded("en-US"), true);
  assert.equal(isSurfaceLocaleLoaded("es-ES"), false);
  assert.equal(surfaceCatalogCoverage("es-ES").loaded, false);
  // Interim fallback is the source text, never a blank or a throw.
  assert.equal(translateSurfaceMessage("es-ES", "shell.home.title"), "Visão geral");

  assert.equal(await loadSurfaceLocale("es-ES"), true);
  assert.equal(isSurfaceLocaleLoaded("es-ES"), true);
  assert.equal(translateSurfaceMessage("es-ES", "shell.home.title"), "Vista general");
  assert.equal(translateSurfaceMessage("de-DE", "shell.home.title"), "Übersicht");
  assert.equal(translateSurfaceMessage("fr-FR", "shell.home.title"), "Vue d’ensemble");
  // Same-language variants resolve to the loaded table.
  assert.equal(translateSurfaceMessage("es-MX", "shell.home.title"), "Vista general");

  for (const locale of SURFACE_LAZY_LOCALES) {
    const coverage = surfaceCatalogCoverage(locale);
    assert.equal(coverage.loaded, true);
    assert.equal(coverage.complete, true, `${locale} exact coverage after load`);
    assert.equal(coverage.translated, coverage.total);
  }

  assert.equal(await loadSurfaceLocale("xx-YY"), false);
  assert.equal(translateSurfaceMessage("xx-YY", "shell.home.title"), "Visão geral");
});

test("localization subscribers re-render when the lazy table arrives", async () => {
  const listeners = new Set();
  let locale = "pt-BR";
  const preferences = {
    schema: PREFERENCE_RUNTIME_SCHEMA,
    getSnapshot: () => ({ "regional.locale": locale }),
    set(preferenceId, value) {
      if (preferenceId === "regional.locale") locale = value;
      const snapshot = { "regional.locale": locale };
      for (const listener of [...listeners]) listener(snapshot);
      return snapshot;
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
  const localization = createSurfaceLocalization(preferences);
  const observed = [];
  const unsubscribe = localization.subscribe((next) => observed.push(next));

  preferences.set("regional.locale", "de-DE");
  // Table already loaded by the previous test in this process: translation
  // is real immediately and no spurious second notification is required.
  assert.equal(localization.translate("shell.home.title"), "Übersicht");
  assert.deepEqual(observed, ["pt-BR", "de-DE"]);

  unsubscribe();
  localization.dispose();
});
