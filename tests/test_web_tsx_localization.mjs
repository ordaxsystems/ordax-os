import assert from "node:assert/strict";
import test from "node:test";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  loadSurfaceLocale,
  surfaceCatalogCoverage,
  surfaceMessageIds,
  translateSurfaceMessage,
} from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily; preload for coverage assertions.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// Canonical pt-BR window/navigation identities, search haystacks and the
// deterministic static-preview snapshot fixture. These are never rendered
// as-is in another locale: display goes through displayCentralName /
// captionId, and the preview fixture only normalizes a pt-BR snapshot.
const ALLOWED_PT_LITERALS = new Set([
  "Central Início",
  "Configurações",
  "Espaços",
  "Inteligência",
  "Início",
  "Navegação segura e privada",
  "Notificações",
  "sábado, 1 de janeiro",
]);

const PT_MARKER = /[ãõáéíóúâêôçà]/iu;

async function webSourceFiles(dir) {
  const entries = await readdir(dir, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) files.push(...await webSourceFiles(full));
    else if (/\.tsx?$/.test(entry.name)) files.push(full);
  }
  return files;
}

function stripComments(source) {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:])\/\/[^\n]*/g, "$1");
}

function stringLiterals(source) {
  const values = [];
  for (const match of source.matchAll(/(["'`])((?:\\.|(?!\1)[^\\])*?)\1/g)) {
    if (!match[2].includes("${") && !/[\n<>;={}]/.test(match[2])) values.push(match[2]);
  }
  for (const match of source.matchAll(/>([^<>{}]{2,160})</g)) {
    const text = match[1].trim();
    if (!/[\n;={}]/.test(text)) values.push(text);
  }
  return values;
}

test("Web tsx/ts sources carry no rendered pt-BR copy outside canonical identities", async () => {
  const files = [
    ...await webSourceFiles(path.join(ROOT, "system/surface/workspace")),
    path.join(ROOT, "system/composition/web/main.tsx"),
    path.join(ROOT, "site/scripts/canonical-preview-entry.tsx"),
  ];
  assert.ok(files.length > 40, "audit must cover the whole Web workspace");
  const offenders = [];
  for (const file of files) {
    const source = stripComments(await readFile(file, "utf8"));
    for (const value of stringLiterals(source)) {
      if (PT_MARKER.test(value) && !ALLOWED_PT_LITERALS.has(value.trim())) {
        offenders.push(`${path.relative(ROOT, file)}: ${value.trim()}`);
      }
    }
    assert.doesNotMatch(
      source,
      /Intl\.(?:DateTimeFormat|NumberFormat)\(\s*['"]pt-BR['"]/,
      `${path.relative(ROOT, file)}: Intl locale must follow the regional preference`,
    );
  }
  assert.deepEqual(offenders, [], `hardcoded pt-BR copy in Web sources:\n${offenders.join("\n")}`);
});

test("every web.* message id referenced by Web sources exists and is complete in all locales", async () => {
  const files = await webSourceFiles(path.join(ROOT, "system/surface/workspace"));
  files.push(path.join(ROOT, "system/composition/web/main.tsx"));
  const referenced = new Set();
  for (const file of files) {
    const source = await readFile(file, "utf8");
    for (const match of source.matchAll(/["'`](web\.[a-zA-Z0-9_.]+)["'`]/g)) {
      referenced.add(match[1]);
    }
  }
  // Threshold reflects dedupe: duplicate web.* ids resolve to their
  // canonical owners (shell.*, store.*, webHome.*) instead of new keys.
  assert.ok(referenced.size > 800, `expected the full web catalog in use, got ${referenced.size}`);
  const known = new Set(surfaceMessageIds());
  assert.deepEqual([...referenced].filter((id) => !known.has(id)), []);
  for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
    assert.equal(surfaceCatalogCoverage(locale).complete, true, `${locale} coverage`);
  }
  const placeholders = (value) => [...value.matchAll(/\{([A-Za-z][A-Za-z0-9]*)\}/g)]
    .map((match) => match[1]).sort();
  for (const id of referenced) {
    const source = translateSurfaceMessage("pt-BR", id);
    for (const locale of ["en-US", "es-ES", "de-DE", "fr-FR"]) {
      const translated = translateSurfaceMessage(locale, id);
      assert.ok(translated.trim(), `${locale}/${id} non-empty`);
      assert.deepEqual(placeholders(translated), placeholders(source), `${locale}/${id} placeholders`);
    }
  }
});
