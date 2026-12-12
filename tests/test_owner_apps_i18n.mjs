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
import { mountOwnerAppsControls } from "../system/surface/ui/owner-apps-controls.mjs";

// The owner catalog is shared; this suite owns only its prefix slice.
const pick = (table, prefixes) => Object.fromEntries(
  Object.entries(table).filter(([id]) =>
    prefixes.some((prefix) => id.startsWith(prefix))));
const OWNER_APPS_SOURCE_MESSAGES = pick(OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES, ["ownerApps."]);
const OWNER_APPS_ENGLISH_MESSAGES = pick(OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES, ["ownerApps."]);
const SURFACE_OWNER_APPS_SPANISH_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES, ["ownerApps."]);
const SURFACE_OWNER_APPS_GERMAN_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES, ["ownerApps."]);
const SURFACE_OWNER_APPS_FRENCH_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES, ["ownerApps."]);

const TABLES = {
  "pt-BR": OWNER_APPS_SOURCE_MESSAGES,
  "en-US": OWNER_APPS_ENGLISH_MESSAGES,
  "es-ES": SURFACE_OWNER_APPS_SPANISH_MESSAGES,
  "de-DE": SURFACE_OWNER_APPS_GERMAN_MESSAGES,
  "fr-FR": SURFACE_OWNER_APPS_FRENCH_MESSAGES,
};

test("owner apps catalog has identical keys in all 5 locales", () => {
  const source = Object.keys(OWNER_APPS_SOURCE_MESSAGES).sort();
  assert.ok(source.length >= 50);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), source, locale);
    for (const [id, text] of Object.entries(table)) {
      assert.equal(typeof text, "string", `${locale} ${id}`);
      assert.ok(text.trim(), `${locale} ${id}`);
      // Placeholders survive translation.
      const wanted = [...OWNER_APPS_SOURCE_MESSAGES[id]
        .matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      const got = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(got, wanted, `${locale} ${id}`);
    }
  }
});

test("every owner apps id used by the UI exists in the catalog", () => {
  const text = readFileSync(
    new URL("../system/surface/ui/owner-apps-controls.mjs", import.meta.url),
    "utf8");
  const used = new Set(
    [...text.matchAll(/"(ownerApps\.[a-zA-Z.]+)"/g)].map((m) => m[1]));
  assert.ok(used.size >= 50);
  for (const id of used) {
    assert.ok(id in OWNER_APPS_SOURCE_MESSAGES, id);
  }
  // No catalog entry is dead weight: every id is rendered somewhere.
  for (const id of Object.keys(OWNER_APPS_SOURCE_MESSAGES)) {
    assert.ok(used.has(id), id);
  }
});

class FakeElement {
  constructor(doc, tag) {
    this.ownerDocument = doc; this.tagName = tag.toUpperCase();
    this.children = []; this.dataset = {}; this.listeners = new Map();
    this.attributes = new Map(); this.hidden = false; this.value = "";
    this.textContent = ""; this.className = ""; this.style = {};
  }
  append(...els) { for (const el of els) { el.parentNode = this; this.children.push(el); } }
  setAttribute(n, v) { this.attributes.set(n, String(v)); }
  getAttribute(n) { return this.attributes.get(n) ?? null; }
  addEventListener(n, fn) { this.listeners.set(n, [...(this.listeners.get(n) ?? []), fn]); }
  dispatch(n) { for (const fn of this.listeners.get(n) ?? []) fn({ target: this, preventDefault() {} }); }
}
const createDocument = () => {
  const doc = { createElement: (tag) => new FakeElement(doc, tag) };
  return doc;
};
function findAll(root, pred, found = []) {
  if (pred(root)) found.push(root);
  for (const c of root.children) findAll(c, pred, found);
  return found;
}
const allText = (root) => findAll(root, () => true)
  .map((el) => el.textContent).filter(Boolean).join("\n");
const settle = async () => { await Promise.resolve(); await new Promise((r) => setTimeout(r, 0)); };
const translateFrom = (table) => (id, params = {}) =>
  (table[id] ?? id).replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));

test("english translate renders tabs, labels and status without pt-BR leaks", async () => {
  const port = { call: async (action) => {
    if (action === "mail.list") return { messages: [] };
    if (action === "mail.send") return { delivered: false };
    return {};
  } };
  const mounted = mountOwnerAppsControls({
    document: createDocument(), port,
    translate: translateFrom(OWNER_APPS_ENGLISH_MESSAGES),
  });
  await settle();
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  assert.deepEqual(tabs.map((t) => t.textContent),
    ["E-mail", "Chat", "Media", "Photos", "Documents"]);
  assert.equal(mounted.element.getAttribute("aria-label"),
    OWNER_APPS_ENGLISH_MESSAGES["ownerApps.ariaLabel"]);
  findAll(mounted.element, (el) => el.dataset.mailSend)[0].dispatch("click");
  await settle();
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, OWNER_APPS_ENGLISH_MESSAGES["ownerApps.mail.noSmtp"]);
  const rendered = allText(mounted.element);
  for (const leak of ["Apps do dono", "Mídia", "Fotos", "Documentos",
    "Salvar rascunho", "Atualizar", "Mensagem", "caixa de saída"]) {
    assert.ok(!rendered.includes(leak), leak);
  }
});

test("without translate the pt-BR source catalog is the fallback", async () => {
  const mounted = mountOwnerAppsControls({ document: createDocument(), port: null });
  await settle();
  const tabs = findAll(mounted.element, (el) => el.dataset.appsTab);
  assert.deepEqual(tabs.map((t) => t.textContent),
    ["E-mail", "Chat", "Mídia", "Fotos", "Documentos"]);
  const status = findAll(mounted.element, (el) => el.dataset.appsStatus)[0];
  assert.equal(status.textContent, OWNER_APPS_SOURCE_MESSAGES["ownerApps.unavailable"]);
});
