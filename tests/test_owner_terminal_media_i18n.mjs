import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES,
  OWNER_TERMINAL_MEDIA_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-terminal-media.mjs";
import {
  SURFACE_OWNER_TERMINAL_MEDIA_SPANISH_MESSAGES,
  SURFACE_OWNER_TERMINAL_MEDIA_GERMAN_MESSAGES,
  SURFACE_OWNER_TERMINAL_MEDIA_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-terminal-media-locales.mjs";
import { translateSurfaceMessage,
  loadSurfaceLocale,
} from "../system/services/i18n/surface.mjs";

// es-ES/de-DE/fr-FR tables load lazily (see surface-locale-tables.mjs);
// preload them so synchronous translation assertions see real tables.
await Promise.all(["es-ES", "de-DE", "fr-FR"].map((locale) => loadSurfaceLocale(locale)));


const TABLES = {
  "pt-BR": OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES,
  "en-US": OWNER_TERMINAL_MEDIA_ENGLISH_MESSAGES,
  "es-ES": SURFACE_OWNER_TERMINAL_MEDIA_SPANISH_MESSAGES,
  "de-DE": SURFACE_OWNER_TERMINAL_MEDIA_GERMAN_MESSAGES,
  "fr-FR": SURFACE_OWNER_TERMINAL_MEDIA_FRENCH_MESSAGES,
};

test("terminal/media catalog has identical keys in all 5 locales", () => {
  const source = Object.keys(OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES).sort();
  assert.ok(source.length >= 50);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), source, locale);
    for (const [id, text] of Object.entries(table)) {
      assert.equal(typeof text, "string", `${locale} ${id}`);
      assert.ok(text.trim(), `${locale} ${id}`);
      // Placeholders survive translation.
      const wanted = [...OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES[id]
        .matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      const got = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(got, wanted, `${locale} ${id}`);
    }
  }
});

test("every terminal/media id used by the UI exists in the catalog", () => {
  const used = new Set();
  for (const file of ["terminal-controls.mjs", "owner-media-controls.mjs"]) {
    const text = readFileSync(
      new URL(`../system/surface/ui/${file}`, import.meta.url), "utf8");
    for (const match of text.matchAll(/"((?:terminal|media)\.[a-zA-Z]+)"/g)) {
      used.add(match[1]);
    }
  }
  assert.ok(used.size >= 45);
  for (const id of used) {
    assert.ok(id in OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES, id);
  }
});

test("surface translate resolves terminal/media in every locale", () => {
  for (const locale of Object.keys(TABLES)) {
    assert.equal(
      translateSurfaceMessage(locale, "terminal.run"),
      TABLES[locale]["terminal.run"], locale);
    assert.equal(
      translateSurfaceMessage(locale, "media.recordingReady", { bytes: 7 }),
      TABLES[locale]["media.recordingReady"].replace("{bytes}", "7"),
      locale);
  }
});
