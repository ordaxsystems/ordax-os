import assert from "node:assert/strict";
import test from "node:test";
import { mountFileSearchControls } from "../system/surface/ui/file-search-controls.mjs";
import { mountBrowserVaultControls } from "../system/surface/ui/browser-vault-controls.mjs";
import { createBrowserOwnerBridge } from "../system/adapters/native/browser-owner-bridge.mjs";
import { mountDevtoolsControls } from "../system/surface/ui/devtools-controls.mjs";
import { mountOwnerAppsControls } from "../system/surface/ui/owner-apps-controls.mjs";
import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";
import {
  OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES,
  OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES,
} from "../system/services/i18n/catalog/owner-devtools-apps-vault.mjs";
import {
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES,
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES,
  SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES,
} from "../system/services/i18n/catalog/owner-devtools-apps-vault-locales.mjs";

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
  removeAttribute(name) { this.attributes.delete(name); }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  removeEventListener(name, listener) {
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((e) => e !== listener));
  }
  dispatch(name, event = {}) {
    const full = { target: this, preventDefault() {}, ...event };
    for (const listener of this.listeners.get(name) ?? []) listener(full);
    return full;
  }
}

const createDocument = () => {
  const documentObject = { createElement: (tag) => new FakeElement(documentObject, tag) };
  return documentObject;
};
function findAll(root, predicate, found = []) {
  if (predicate(root)) found.push(root);
  for (const child of root.children) findAll(child, predicate, found);
  return found;
}
const byText = (root, text) => findAll(root, (el) => el.textContent === text)[0] ?? null;
const settle = async () => { await Promise.resolve(); await new Promise((r) => setTimeout(r, 0)); };
const rootOf = (documentObject) => new FakeElement(documentObject, "div");

test("file search UI consumes the port: search, results, open, refresh, clear", async () => {
  const documentObject = createDocument();
  const calls = [];
  let snapshot = { state: "ready", indexedEntries: 3 };
  const port = {
    async search(query, options) {
      calls.push(["search", query, options]);
      return [{
        path: "/Documentos/nota.txt", name: "nota.txt", kind: "file",
        match: "both", snippet: "…conteúdo da nota…", score: 90,
      }];
    },
    async refresh() { calls.push(["refresh"]); return snapshot; },
    clearIndex() { calls.push(["clear"]); snapshot = { state: "idle", indexedEntries: 0 }; return snapshot; },
    getSnapshot: () => snapshot,
    subscribe: () => () => {},
  };
  const opened = [];
  const root = rootOf(documentObject);
  mountFileSearchControls(root, { documentObject, port, onOpen: (r) => opened.push(r.path) });
  const input = findAll(root, (el) => el.tagName === "INPUT")[0];
  input.value = "nota";
  byText(root, "Buscar").dispatch("click");
  await settle();
  assert.deepEqual(calls[0], ["search", "nota", { limit: 50 }]);
  assert.ok(byText(root, "nota.txt"));
  assert.ok(byText(root, "/Documentos/nota.txt"));
  assert.ok(byText(root, "nome e conteúdo"));
  findAll(root, (el) => el.dataset.path === "/Documentos/nota.txt")[0].dispatch("click");
  assert.deepEqual(opened, ["/Documentos/nota.txt"]);
  byText(root, "Atualizar índice").dispatch("click");
  await settle();
  byText(root, "Limpar índice").dispatch("click");
  assert.deepEqual(calls.slice(1), [["refresh"], ["clear"]]);
});

test("file search UI without port says unavailable, never fakes", () => {
  const documentObject = createDocument();
  const root = rootOf(documentObject);
  mountFileSearchControls(root, { documentObject, port: null });
  assert.ok(byText(root, "Busca de arquivos indisponível neste host."));
});

test("browser vault UI: list/save/reveal/hide/autofill/delete + extensions", async () => {
  const documentObject = createDocument();
  const calls = [];
  const bridge = {
    async vaultList() {
      calls.push(["vaultList"]);
      return { entries: [{ id: "e1", origin: "https://exemplo.com", username: "dono", label: "" }] };
    },
    async vaultSave(fields) { calls.push(["vaultSave", fields]); return { entry: { id: "e2" } }; },
    async vaultReveal(id) { calls.push(["vaultReveal", id]); return { entry: { id, password: "segredo" } }; },
    async vaultDelete(id) { calls.push(["vaultDelete", id]); return { deleted: id }; },
    async vaultAutofill(tabId, id) { calls.push(["vaultAutofill", tabId, id]); return { autofill: "filled" }; },
    async extensionsList() {
      calls.push(["extensionsList"]);
      return { extensions: [{ id: "x1", name: "Bloqueador", enabled: true }] };
    },
    async extensionsInstall(path) { calls.push(["extensionsInstall", path]); return { extension: { id: "x2" } }; },
    async extensionsSetEnabled(id, enabled) { calls.push(["extensionsSetEnabled", id, enabled]); return {}; },
    async extensionsRemove(id) { calls.push(["extensionsRemove", id]); return {}; },
  };
  const root = rootOf(documentObject);
  mountBrowserVaultControls(root, { documentObject, bridge, getActiveTabId: () => "tab-1" });
  await settle();
  assert.ok(byText(root, "https://exemplo.com"));
  assert.ok(byText(root, "Bloqueador"));
  // Senha não aparece na lista; só após Mostrar, e some no Ocultar.
  assert.equal(byText(root, "segredo"), null);
  byText(root, "Mostrar").dispatch("click");
  await settle();
  assert.ok(byText(root, "segredo"));
  byText(root, "Ocultar").dispatch("click");
  await settle();
  assert.equal(findAll(root, (el) => el.textContent === "segredo" && !el.hidden).length, 0);
  byText(root, "Preencher na aba").dispatch("click");
  await settle();
  assert.ok(calls.some((c) => c[0] === "vaultAutofill" && c[1] === "tab-1" && c[2] === "e1"));
  const inputs = findAll(root, (el) => el.tagName === "INPUT");
  inputs[0].value = "https://novo.com";
  inputs[1].value = "eu";
  inputs[2].value = "pw";
  byText(root, "Salvar senha").dispatch("click");
  await settle();
  assert.ok(calls.some((c) => c[0] === "vaultSave" && c[1].origin === "https://novo.com"));
  assert.equal(inputs[2].value, "");
  byText(root, "Desativar").dispatch("click");
  await settle();
  assert.ok(calls.some((c) => c[0] === "extensionsSetEnabled" && c[2] === false));
  inputs[4].value = "/home/dono/ext";
  byText(root, "Instalar extensão").dispatch("click");
  await settle();
  assert.ok(calls.some((c) => c[0] === "extensionsInstall" && c[1] === "/home/dono/ext"));
});

test("browser vault UI without bridge says unavailable", () => {
  const documentObject = createDocument();
  const root = rootOf(documentObject);
  mountBrowserVaultControls(root, { documentObject, bridge: null });
  assert.ok(findAll(root, (el) => el.textContent.includes("indisponíveis neste host")).length > 0);
});

test("owner bridge: request/response by requestId, error token, timeout", async () => {
  const listeners = new Map();
  const sent = [];
  const windowRef = {
    location: { protocol: "http:", hostname: "127.0.0.1" },
    ordaxDesktopBrowser: { postMessage: (raw) => { sent.push(JSON.parse(raw)); return true; } },
    addEventListener: (name, fn) => listeners.set(name, fn),
    removeEventListener: (name) => listeners.delete(name),
  };
  const bridge = createBrowserOwnerBridge(windowRef, { timeoutMs: 30 });
  assert.ok(bridge);
  const listPromise = bridge.vaultList();
  assert.equal(sent[0].type, "vault.list");
  assert.match(sent[0].requestId, /^[a-z][a-z0-9-]{0,63}$/);
  listeners.get("ordax-browser-host")({
    detail: { type: "vault.result", requestId: sent[0].requestId, ok: true, entries: [] },
  });
  assert.deepEqual((await listPromise).entries, []);
  const savePromise = bridge.vaultSave({ origin: "https://x.com", username: "u", password: "p" });
  listeners.get("ordax-browser-host")({
    detail: { type: "vault.result", requestId: sent[1].requestId, ok: false, error: "invalid-origin" },
  });
  await assert.rejects(savePromise, (error) => error.code === "invalid-origin");
  await assert.rejects(bridge.extensionsList(), (error) => error.code === "owner-bridge-timeout");
  bridge.dispose();
  assert.equal(createBrowserOwnerBridge({ addEventListener() {}, removeEventListener() {} }), null);
});

test("devtools/apps/vault labels localize through the catalog in all 5 locales", () => {
  const catalogs = {
    "pt-BR": OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES,
    "en-US": OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES,
    "es-ES": SURFACE_OWNER_DEVTOOLS_APPS_VAULT_SPANISH_MESSAGES,
    "de-DE": SURFACE_OWNER_DEVTOOLS_APPS_VAULT_GERMAN_MESSAGES,
    "fr-FR": SURFACE_OWNER_DEVTOOLS_APPS_VAULT_FRENCH_MESSAGES,
  };
  const keys = Object.keys(catalogs["pt-BR"]).sort();
  assert.equal(keys.length, 256);
  const params = { message: "m", count: 2, branch: "main", summary: "s", path: "/p", label: "l", origin: "o", title: "t", name: "n", words: 3 };
  for (const [locale, catalog] of Object.entries(catalogs)) {
    assert.deepEqual(Object.keys(catalog).sort(), keys, `${locale} key parity`);
    for (const key of keys) {
      assert.equal(
        translateSurfaceMessage(locale, key, params),
        catalog[key].replace(/\{(\w+)\}/g, (_m, k) => String(params[k])),
        `${locale} ${key} is wired into the Surface catalog`,
      );
    }
  }
  const en = (id, values) => translateSurfaceMessage("en-US", id, values);
  const doc = createDocument();
  const devtoolsRoot = rootOf(doc);
  const devtools = mountDevtoolsControls(devtoolsRoot, { documentObject: doc, translate: en });
  assert.ok(byText(devtoolsRoot, "Repository"));
  assert.ok(byText(devtoolsRoot, "Devtools unavailable on this host (no backend connected)."));
  devtools.destroy();
  const appsRoot = rootOf(doc);
  mountOwnerAppsControls(appsRoot, { documentObject: doc, translate: en });
  assert.ok(byText(appsRoot, "Owner apps"));
  assert.ok(byText(appsRoot, "Media"));
  assert.ok(byText(appsRoot, "Apps unavailable on this host."));
  const vaultRoot = rootOf(doc);
  mountBrowserVaultControls(vaultRoot, { documentObject: doc, translate: en });
  assert.ok(byText(vaultRoot, "Browser passwords"));
  assert.ok(byText(vaultRoot, "Passwords/extensions unavailable on this host (no browser bridge)."));
  // Without an injected translate the pt-BR source catalog is the fallback.
  const fallbackRoot = rootOf(doc);
  mountOwnerAppsControls(fallbackRoot, { documentObject: doc });
  assert.ok(byText(fallbackRoot, "Apps do dono"));
  assert.ok(byText(fallbackRoot, "Mídia"));
});

test("file search clear invalidates an in-flight search answer", async () => {
  const documentObject = createDocument();
  let resolveSearch;
  const port = {
    search: () => new Promise((resolve) => { resolveSearch = resolve; }),
    async refresh() { return { state: "ready", indexedEntries: 1 }; },
    clearIndex() { return { state: "idle", indexedEntries: 0 }; },
    getSnapshot: () => ({ state: "idle", indexedEntries: 0 }),
    subscribe: () => () => {},
  };
  const root = rootOf(documentObject);
  mountFileSearchControls(root, { documentObject, port });
  const input = findAll(root, (el) => el.tagName === "INPUT")[0];
  input.value = "nota";
  byText(root, "Buscar").dispatch("click");
  byText(root, "Limpar índice").dispatch("click");
  resolveSearch([{
    path: "/nota.txt", name: "nota.txt", kind: "file",
    match: "name", snippet: null, score: 60,
  }]);
  await settle();
  assert.equal(byText(root, "nota.txt"), null);
});
