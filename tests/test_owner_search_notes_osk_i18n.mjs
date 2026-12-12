import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  OWNER_SYSTEM_PANELS_SOURCE_MESSAGES,
  OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-system-panels.mjs";
import {
  SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES,
  SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-system-panels-locales.mjs";
import { mountFileSearchControls } from "../system/surface/ui/file-search-controls.mjs";
import { mountOwnerNotesControls } from "../system/surface/ui/owner-notes-controls.mjs";
import {
  attachOnScreenKeyboard,
  detachOnScreenKeyboard,
  oskRows,
} from "../system/surface/ui/osk.mjs";

// The owner catalog is shared; this suite owns only its prefix slice.
const pick = (table, prefixes) => Object.fromEntries(
  Object.entries(table).filter(([id]) =>
    prefixes.some((prefix) => id.startsWith(prefix))));
const OWNER_SEARCH_NOTES_OSK_SOURCE_MESSAGES = pick(OWNER_SYSTEM_PANELS_SOURCE_MESSAGES, ["fileSearch.", "notes.", "osk."]);
const OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES = pick(OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES, ["fileSearch.", "notes.", "osk."]);
const SURFACE_OWNER_SEARCH_NOTES_OSK_SPANISH_MESSAGES = pick(SURFACE_OWNER_SYSTEM_PANELS_SPANISH_MESSAGES, ["fileSearch.", "notes.", "osk."]);
const SURFACE_OWNER_SEARCH_NOTES_OSK_GERMAN_MESSAGES = pick(SURFACE_OWNER_SYSTEM_PANELS_GERMAN_MESSAGES, ["fileSearch.", "notes.", "osk."]);
const SURFACE_OWNER_SEARCH_NOTES_OSK_FRENCH_MESSAGES = pick(SURFACE_OWNER_SYSTEM_PANELS_FRENCH_MESSAGES, ["fileSearch.", "notes.", "osk."]);

const TABLES = {
  "pt-BR": OWNER_SEARCH_NOTES_OSK_SOURCE_MESSAGES,
  "en-US": OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES,
  "es-ES": SURFACE_OWNER_SEARCH_NOTES_OSK_SPANISH_MESSAGES,
  "de-DE": SURFACE_OWNER_SEARCH_NOTES_OSK_GERMAN_MESSAGES,
  "fr-FR": SURFACE_OWNER_SEARCH_NOTES_OSK_FRENCH_MESSAGES,
};

// Like translateSurfaceMessage: unknown ids throw, {param} interpolates.
const translateFrom = (table) => (id, params = {}) => {
  const text = table[id];
  if (typeof text !== "string") throw new TypeError(`Unknown message: ${id}`);
  return text.replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
};

test("search/notes/osk catalog has identical keys in all 5 locales", () => {
  const source = Object.keys(OWNER_SEARCH_NOTES_OSK_SOURCE_MESSAGES).sort();
  assert.ok(source.length >= 55);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), source, locale);
    for (const [id, text] of Object.entries(table)) {
      assert.equal(typeof text, "string", `${locale} ${id}`);
      assert.ok(text.trim(), `${locale} ${id}`);
      // Placeholders survive translation.
      const wanted = [...OWNER_SEARCH_NOTES_OSK_SOURCE_MESSAGES[id]
        .matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      const got = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(got, wanted, `${locale} ${id}`);
    }
  }
});

test("every search/notes/osk id used by the UI exists in the catalog", () => {
  const used = new Set();
  for (const file of [
    "file-search-controls.mjs",
    "owner-notes-controls.mjs",
    "osk.mjs",
  ]) {
    const text = readFileSync(
      new URL(`../system/surface/ui/${file}`, import.meta.url), "utf8");
    for (const match of text.matchAll(/"((?:fileSearch|notes|osk)\.[a-zA-Z]+)"/g)) {
      used.add(match[1]);
    }
  }
  assert.ok(used.size >= 55);
  for (const id of used) {
    assert.ok(id in OWNER_SEARCH_NOTES_OSK_SOURCE_MESSAGES, id);
  }
});

test("en-US copy carries no pt-BR, except osk keyboard data", () => {
  const portuguese = /[ãõáéíóúâêôç]|\b(?:arquivos|buscar|espaço|notas|tarefas|teclado)\b/iu;
  for (const [id, text] of Object.entries(OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES)) {
    if (id === "osk.accentRows" || id === "osk.accentsLabel") continue;
    assert.equal(portuguese.test(text), false, `${id}: ${text}`);
  }
  assert.equal(OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES["osk.space"], "Space");
});

test("osk accent rows are per-locale keyboard data, pt-BR by default", () => {
  const pt = oskRows({ accents: true }).flat();
  for (const key of ["ç", "á", "é", "í", "ó", "ú", "â", "ê", "ô", "ã", "õ", "à", "ü"]) {
    assert.ok(pt.includes(key), key);
  }
  const en = oskRows({
    accents: true,
    translate: translateFrom(OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES),
  }).flat();
  assert.ok(en.includes("ñ"));
  assert.equal(en.includes("â"), false);
  assert.equal(en.includes("õ"), false);

  const de = translateFrom(SURFACE_OWNER_SEARCH_NOTES_OSK_GERMAN_MESSAGES);
  assert.ok(oskRows({ accents: true, translate: de }).flat().includes("ß"));
  const deShifted = oskRows({ accents: true, shift: true, translate: de }).flat();
  assert.ok(deShifted.includes("ẞ"));
  assert.ok(deShifted.includes("Ä"));

  const fr = oskRows({
    accents: true,
    translate: translateFrom(SURFACE_OWNER_SEARCH_NOTES_OSK_FRENCH_MESSAGES),
  }).flat();
  for (const key of ["à", "é", "è", "ë", "ç"]) assert.ok(fr.includes(key), key);

  const es = oskRows({
    accents: true,
    translate: translateFrom(SURFACE_OWNER_SEARCH_NOTES_OSK_SPANISH_MESSAGES),
  }).flat();
  for (const key of ["ñ", "¡", "¿"]) assert.ok(es.includes(key), key);
});

class FakeElement {
  constructor(documentObject, tagName) {
    this.ownerDocument = documentObject;
    this.tagName = tagName.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.attributes = new Map();
    this.parentNode = null;
    this.hidden = false;
    this.value = "";
    this.textContent = "";
    this.checked = false;
  }
  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }
  replaceChildren(...elements) {
    this.children = [];
    this.append(...elements);
  }
  removeChild(element) {
    const index = this.children.indexOf(element);
    if (index < 0) throw new Error("child not found");
    this.children.splice(index, 1);
    element.parentNode = null;
    return element;
  }
  remove() { this.parentNode?.removeChild(this); }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  removeEventListener(name, listener) {
    this.listeners.set(name,
      (this.listeners.get(name) ?? []).filter((e) => e !== listener));
  }
}

function createDocument() {
  const listeners = new Map();
  const documentObject = {
    activeElement: null,
    createElement: (tag) => new FakeElement(documentObject, tag),
    addEventListener(name, listener) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(listener);
    },
    dispatch(name, event) {
      for (const listener of listeners.get(name) ?? []) listener(event);
    },
    querySelector(selector) {
      if (selector !== ".ordax-osk") return null;
      return documentObject.body.children
        .find((el) => el.className === "ordax-osk") ?? null;
    },
  };
  documentObject.head = new FakeElement(documentObject, "head");
  documentObject.body = new FakeElement(documentObject, "body");
  return documentObject;
}

function allText(root, found = []) {
  if (root.textContent) found.push(root.textContent);
  for (const child of root.children) allText(child, found);
  return found;
}
function findAll(root, predicate, found = []) {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
}

test("osk panel in en-US says Space, never Espaço; pt-BR fallback intact", () => {
  const enDoc = createDocument();
  const enTranslate = translateFrom(OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES);
  assert.equal(attachOnScreenKeyboard(enDoc, { translate: enTranslate }), true);
  enDoc.dispatch("focusin", {
    target: { tagName: "INPUT", type: "text", value: "" },
  });
  const panel = enDoc.querySelector(".ordax-osk");
  assert.ok(panel);
  assert.equal(panel.getAttribute("aria-label"), "On-screen keyboard");
  const labels = allText(panel);
  assert.ok(labels.includes("Space"), labels.join(" "));
  assert.equal(labels.includes("Espaço"), false);
  assert.ok(labels.includes("áé"));
  const ariaLabels = findAll(panel, (el) => el.getAttribute?.("aria-label"))
    .map((el) => el.getAttribute("aria-label"));
  assert.ok(ariaLabels.includes("Backspace"));
  assert.ok(ariaLabels.includes("Close keyboard"));
  assert.equal(detachOnScreenKeyboard(enDoc), true);

  // Old callers pass only the document: pt-BR source fallback.
  const ptDoc = createDocument();
  assert.equal(attachOnScreenKeyboard(ptDoc), true);
  ptDoc.dispatch("focusin", {
    target: { tagName: "INPUT", type: "password", value: "" },
  });
  const ptPanel = ptDoc.querySelector(".ordax-osk");
  assert.equal(ptPanel.getAttribute("aria-label"), "Teclado virtual");
  assert.ok(allText(ptPanel).includes("Espaço"));
  // Re-attaching with a translate localizes without duplicating listeners.
  assert.equal(attachOnScreenKeyboard(ptDoc, { translate: enTranslate }), false);
  assert.ok(allText(ptPanel).includes("Space"));
  assert.equal(allText(ptPanel).includes("Espaço"), false);
  assert.equal(detachOnScreenKeyboard(ptDoc), true);
});

test("file search and notes render en-US via translate, pt-BR without", async () => {
  const enTranslate = translateFrom(OWNER_SEARCH_NOTES_OSK_ENGLISH_MESSAGES);

  const searchDoc = createDocument();
  const search = mountFileSearchControls({
    documentObject: searchDoc,
    port: null,
    translate: enTranslate,
  });
  assert.ok(allText(search.element).includes("Search files"));
  assert.ok(allText(search.element)
    .includes("File search is unavailable on this host."));

  const notesDoc = createDocument();
  const notes = mountOwnerNotesControls({
    documentObject: notesDoc,
    port: null,
    translate: enTranslate,
  });
  assert.ok(allText(notes.element).includes("Notes and tasks"));
  assert.ok(allText(notes.element).includes("Notes are unavailable on this host."));
  notes.destroy();

  const ptSearch = mountFileSearchControls({
    documentObject: createDocument(),
    port: null,
  });
  assert.ok(allText(ptSearch.element).includes("Buscar arquivos"));

  const ptNotes = mountOwnerNotesControls({
    documentObject: createDocument(),
    port: null,
  });
  assert.ok(allText(ptNotes.element).includes("Notas e tarefas"));
  ptNotes.destroy();
});
