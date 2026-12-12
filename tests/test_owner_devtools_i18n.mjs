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
  DEVTOOLS_TABS,
  mountDevtoolsControls,
} from "../system/surface/ui/devtools-controls.mjs";

// The owner catalog is shared; this suite owns only its prefix slice.
const pick = (table, prefixes) => Object.fromEntries(
  Object.entries(table).filter(([id]) =>
    prefixes.some((prefix) => id.startsWith(prefix))));
const OWNER_DEVTOOLS_SOURCE_MESSAGES = pick(OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES, ["devtools."]);
const OWNER_DEVTOOLS_ENGLISH_MESSAGES = pick(OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES, ["devtools."]);
const SURFACE_OWNER_DEVTOOLS_SPANISH_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES, ["devtools."]);
const SURFACE_OWNER_DEVTOOLS_GERMAN_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES, ["devtools."]);
const SURFACE_OWNER_DEVTOOLS_FRENCH_MESSAGES = pick(SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES, ["devtools."]);

const TABLES = {
  "pt-BR": OWNER_DEVTOOLS_SOURCE_MESSAGES,
  "en-US": OWNER_DEVTOOLS_ENGLISH_MESSAGES,
  "es-ES": SURFACE_OWNER_DEVTOOLS_SPANISH_MESSAGES,
  "de-DE": SURFACE_OWNER_DEVTOOLS_GERMAN_MESSAGES,
  "fr-FR": SURFACE_OWNER_DEVTOOLS_FRENCH_MESSAGES,
};

test("devtools catalog has identical keys in all 5 locales", () => {
  const source = Object.keys(OWNER_DEVTOOLS_SOURCE_MESSAGES).sort();
  assert.ok(source.length >= 90);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), source, locale);
    for (const [id, text] of Object.entries(table)) {
      assert.equal(typeof text, "string", `${locale} ${id}`);
      assert.ok(text.trim(), `${locale} ${id}`);
      // Placeholders survive translation.
      const wanted = [...OWNER_DEVTOOLS_SOURCE_MESSAGES[id]
        .matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      const got = [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(got, wanted, `${locale} ${id}`);
    }
  }
});

test("every devtools id used by the UI exists in the catalog, and vice versa", () => {
  const text = readFileSync(
    new URL("../system/surface/ui/devtools-controls.mjs", import.meta.url), "utf8");
  const used = new Set();
  for (const match of text.matchAll(/"(devtools\.[a-zA-Z.-]+)"/g)) used.add(match[1]);
  // Tab labels are built as `devtools.tab.${tabId}`.
  for (const tabId of DEVTOOLS_TABS) used.add(`devtools.tab.${tabId}`);
  assert.ok(used.size >= 90);
  for (const id of used) {
    assert.ok(id in OWNER_DEVTOOLS_SOURCE_MESSAGES, id);
  }
  assert.deepEqual(
    [...used].sort(), Object.keys(OWNER_DEVTOOLS_SOURCE_MESSAGES).sort());
  // No loose visible PT literals left in the module (counts, states).
  for (const leak of ["arquivo(s)", "item(ns)", "caracteres)", '"rodando"', '"parada"']) {
    assert.ok(!text.includes(leak), leak);
  }
});

// Minimal fake DOM (same shape as test_devtools_controls.mjs).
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
    this.readOnly = false;
    this.checked = false;
    this.value = "";
    this.textContent = "";
  }

  append(...elements) {
    for (const element of elements) {
      element.parentNode = this;
      this.children.push(element);
    }
  }
  removeChild(element) {
    const index = this.children.indexOf(element);
    if (index < 0) throw new Error("child not found");
    this.children.splice(index, 1);
    element.parentNode = null;
    return element;
  }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  removeEventListener(name, listener) {
    const list = this.listeners.get(name) ?? [];
    this.listeners.set(name, list.filter((entry) => entry !== listener));
  }
  dispatch(name) {
    for (const listener of this.listeners.get(name) ?? []) {
      listener({ target: this, preventDefault() {} });
    }
  }
}

function findAll(root, predicate, found = []) {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
}
const settle = async () => {
  await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
};

function tableTranslate(table) {
  return (id, params = {}) => (table[id] ?? id)
    .replace(/\{(\w+)\}/g, (_m, k) => String(params[k] ?? `{${k}}`));
}

async function exerciseCounts(options) {
  const documentObject = {
    createElement: (tagName) => new FakeElement(documentObject, tagName),
  };
  const handlers = {
    "git.status": () => ({
      branch: "main",
      entries: [{ path: "a.txt", status: "M " }, { path: "b.txt", status: "??" }],
    }),
    "editor.tree": () => ({ entries: [{ path: "src", type: "file" }] }),
    "editor.read": () => ({ content: "abc" }),
    "containers.list": () => ({ containers: [{ name: "web", running: true }] }),
    "vm.list": () => ({ vms: [{ name: "dev-vm", running: false }] }),
  };
  const port = { devtools: async (action) => handlers[action]() };
  const mounted = mountDevtoolsControls(
    { document: documentObject, port, repo: "/repo", ...options });
  const root = mounted.element;
  const action = (name) => findAll(root, (el) => el.dataset.devtoolsAction === name)[0];
  const output = (tab) => findAll(root, (el) => el.dataset.devtoolsOutput === tab)[0];
  const allText = () => findAll(root, () => true).map((el) => el.textContent).join("\n");

  action("git.status").dispatch("click");
  await settle();
  const gitOutput = output("git").textContent;
  action("editor.tree").dispatch("click");
  await settle();
  const treeOutput = output("editor").textContent;
  findAll(root, (el) => el.dataset.devtoolsEditorEntry)[0].dispatch("click");
  await settle();
  const readOutput = output("editor").textContent;
  action("containers.list").dispatch("click");
  await settle();
  const containersOutput = output("containers-vm").textContent;
  action("vm.list").dispatch("click");
  await settle();
  const vmOutput = output("containers-vm").textContent;
  const text = allText();
  mounted.destroy();
  return { gitOutput, treeOutput, readOutput, containersOutput, vmOutput, text };
}

test("en-US translate renders counts and states in English, no PT leak", async () => {
  const en = OWNER_DEVTOOLS_ENGLISH_MESSAGES;
  const result = await exerciseCounts({ translate: tableTranslate(en) });
  assert.equal(result.gitOutput, "Branch: main\n2 changed file(s).");
  assert.equal(result.treeOutput, ".: 1 item(s)");
  assert.equal(result.readOutput, "src (3 characters)");
  assert.equal(result.containersOutput, "1 item(s)");
  assert.equal(result.vmOutput, "1 item(s)");
  assert.match(result.text, /web — running/);
  assert.match(result.text, /dev-vm — stopped/);
  assert.match(result.text, /everything clickable, no keyboard/);
  for (const leak of ["arquivo(s)", "item(ns)", "caracteres", "rodando", "parada",
    "sincronização", "Repositório", "Máquinas virtuais"]) {
    assert.ok(!result.text.includes(leak), leak);
    assert.ok(!result.gitOutput.includes(leak), leak);
  }
});

test("without translate the pt-BR source catalog is the fallback", async () => {
  const result = await exerciseCounts({});
  assert.equal(result.gitOutput, "Branch: main\n2 arquivo(s) alterado(s).");
  assert.equal(result.treeOutput, ".: 1 item(ns)");
  assert.equal(result.readOutput, "src (3 caracteres)");
  assert.equal(result.containersOutput, "1 item(ns)");
  assert.match(result.text, /web — rodando/);
  assert.match(result.text, /dev-vm — parada/);
  assert.match(result.text, /tudo clicável, sem teclado/);
});

test("broken translate falls back to source instead of raw ids", async () => {
  const result = await exerciseCounts({
    translate: () => { throw new Error("unknown message"); },
  });
  assert.equal(result.gitOutput, "Branch: main\n2 arquivo(s) alterado(s).");
  assert.ok(!result.text.includes("devtools."), "no raw message ids");
});
