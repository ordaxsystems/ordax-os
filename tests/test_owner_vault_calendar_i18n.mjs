import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES,
  OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-devtools-apps-vault.mjs";
import {
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES,
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES,
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-devtools-apps-vault-locales.mjs";
import {
  OWNER_SYSTEM_PANELS_SOURCE_MESSAGES,
  OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-system-panels.mjs";
import {
  SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-system-panels-locales.mjs";

// The owner catalog is shared; this suite owns only its prefix slice.
const pick = (table, prefixes) => Object.fromEntries(
  Object.entries(table).filter(([id]) =>
    prefixes.some((prefix) => id.startsWith(prefix))));
// Vault/extensions live in owner-devtools-apps-vault; calendar/contacts
// in owner-system-panels. One owner per key, no duplicate catalog.
const slice = (dav, panels) => ({
  ...pick(dav, ["browserVault.", "extensions."]),
  ...pick(panels, ["calendarContacts."]),
});
const OWNER_VAULT_CALENDAR_SOURCE_MESSAGES = slice(
  OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES, OWNER_SYSTEM_PANELS_SOURCE_MESSAGES);
const OWNER_VAULT_CALENDAR_ENGLISH_MESSAGES = slice(
  OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES, OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES);
const TABLES = {
  "pt-BR": OWNER_VAULT_CALENDAR_SOURCE_MESSAGES,
  "en-US": OWNER_VAULT_CALENDAR_ENGLISH_MESSAGES,
  "es-ES": slice(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES,
    SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES),
  "de-DE": slice(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES,
    SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES),
  "fr-FR": slice(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES,
    SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES),
};

test("vault/calendar catalog has identical keys in all 5 locales", () => {
  const source = Object.keys(OWNER_VAULT_CALENDAR_SOURCE_MESSAGES).sort();
  assert.ok(source.length >= 50);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), source, locale);
    for (const [id, text] of Object.entries(table)) {
      assert.equal(typeof text, "string", `${locale} ${id}`);
      assert.ok(text.trim(), `${locale} ${id}`);
      // Placeholders survive translation.
      const wanted = [...OWNER_VAULT_CALENDAR_SOURCE_MESSAGES[id]
        .matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      const got = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(got, wanted, `${locale} ${id}`);
    }
  }
});

test("every vault/calendar id used by the UI exists in the catalog", () => {
  const used = new Set();
  for (const file of ["browser-vault-controls.mjs", "calendar-contacts-controls.mjs"]) {
    const text = readFileSync(
      new URL(`../system/surface/ui/${file}`, import.meta.url), "utf8");
    for (const match of text.matchAll(/"((?:browserVault|extensions|calendarContacts)\.[a-zA-Z.]+)"/g)) {
      used.add(match[1]);
    }
  }
  assert.ok(used.size >= 50);
  for (const id of used) {
    assert.ok(id in OWNER_VAULT_CALENDAR_SOURCE_MESSAGES, id);
  }
  // No dead catalog ids either: every message is rendered somewhere.
  for (const id of Object.keys(OWNER_VAULT_CALENDAR_SOURCE_MESSAGES)) {
    assert.ok(used.has(id), `unused catalog id ${id}`);
  }
});

test("english vault/calendar copy carries no Portuguese markers", () => {
  const marker = /(?:[ãõáéíóúâêôç])|\b(?:senha|senhas|extensões|calendário|contatos|nenhum|nenhuma|excluir|salvar|indisponível|indisponíveis|adicionar|importar|exportar|mostrar|ocultar|ativa|desativada|erro|arquivo|novos|atualizados|ignorados)\b/iu;
  for (const [id, text] of Object.entries(OWNER_VAULT_CALENDAR_ENGLISH_MESSAGES)) {
    assert.equal(marker.test(text), false, `${id}: ${text}`);
  }
});
