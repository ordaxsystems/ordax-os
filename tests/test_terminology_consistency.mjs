import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  surfaceMessageIds,
  translateSurfaceMessage,
  loadSurfaceLocale,
} from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));


// Canonical terminology per concept/locale lives in docs/LOCALIZATION.md
// ("Terminology glossary"). This trap fails when a rejected variant returns
// to either catalog (first-run or shared Surface), in any locale.
const LOCALES = ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"];

// Variants rejected in every locale and catalog.
const REJECTED_EVERYWHERE = [
  { pattern: /(?<![\p{L}])Ordax(?![\p{L}])/u, canonical: "OrdaX" },
  { pattern: /\.\.\./, canonical: "… (single ellipsis character)" },
  { pattern: /(?<![\p{L}])Réglages(?![\p{L}])/u, canonical: "Paramètres (fr settings)" },
  { pattern: /(?<![\p{L}])Configurações(?![\p{L}])/u, canonical: "Ajustes (pt settings)" },
  { pattern: /(?<![\p{L}])Pesquisar(?![\p{L}])/u, canonical: "Buscar (pt search)" },
  { pattern: /(?<![\p{L}])OrdaX account(?![\p{L}])/u, canonical: "OrdaX Account" },
];

function violationsIn(strings) {
  const found = [];
  for (const value of strings) {
    if (typeof value !== "string") continue;
    for (const { pattern, canonical } of REJECTED_EVERYWHERE) {
      if (pattern.test(value)) found.push(`${JSON.stringify(value)} -> use ${canonical}`);
    }
  }
  return found;
}

function surfaceStrings() {
  return LOCALES.flatMap((locale) =>
    surfaceMessageIds().map((id) => translateSurfaceMessage(locale, id)),
  );
}

function firstRunStrings() {
  // TABLES is not exported; the catalog source itself is the string inventory
  // (keys are the pt-BR source strings, values the translations).
  const source = readFileSync(
    new URL("../system/services/i18n/first-run.mjs", import.meta.url),
    "utf8",
  );
  return [...source.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((match) => match[1]);
}

test("terminology trap rejects known divergent variants (negative control)", () => {
  const bad = [
    "Ordax Intelligence",
    "Verificando...",
    "dans les Réglages",
    "Configurações e membros",
    "Pesquisar aplicativos",
    "OrdaX account",
  ];
  assert.equal(violationsIn(bad).length, bad.length);
  assert.deepEqual(violationsIn(["OrdaX Intelligence", "Verificando…", "Paramètres"]), []);
});

test("shared Surface catalog uses canonical terminology in every locale", () => {
  assert.deepEqual(violationsIn(surfaceStrings()), []);
});

test("first-run catalog uses canonical terminology in every locale", () => {
  assert.deepEqual(violationsIn(firstRunStrings()), []);
});

test("destination and concept labels match the glossary", () => {
  const expected = {
    "app.settings.title": { "pt-BR": "Ajustes", "en-US": "Settings", "es-ES": "Ajustes", "de-DE": "Einstellungen", "fr-FR": "Paramètres" },
    "app.store.title": { "pt-BR": "Loja", "en-US": "Store", "es-ES": "Tienda", "de-DE": "Store", "fr-FR": "Boutique" },
    "meridian.text.0426": { "pt-BR": "Ajustes e membros" },
    "meridian.text.1001": { "pt-BR": "Componente da Loja" },
    "meridian.text.0462": { "pt-BR": "Criar Space", "en-US": "Create Space" },
    "meridian.text.0836": { "pt-BR": "Seus Spaces", "en-US": "Your Spaces" },
    "shell.launcher.search": { "pt-BR": "Buscar aplicativos" },
    "store.search.label": { "pt-BR": "Buscar aplicativos verificados" },
  };
  for (const [id, perLocale] of Object.entries(expected)) {
    for (const [locale, value] of Object.entries(perLocale)) {
      assert.equal(translateSurfaceMessage(locale, id), value, `${id} ${locale}`);
    }
  }
});
