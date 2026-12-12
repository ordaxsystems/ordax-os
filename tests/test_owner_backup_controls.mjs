import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { mountOwnerBackupControls } from "../system/surface/ui/owner-backup-controls.mjs";
import { createOwnerSystemPorts } from "../system/composition/native/owner-direct.mjs";
import { loadSurfaceLocale, translateSurfaceMessage } from "../system/services/i18n/surface.mjs";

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
    this.disabled = false;
    this.value = "";
    this.textContent = "";
    this.className = "";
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
  remove() { this.parentNode?.removeChild(this); }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  removeEventListener(name, listener) {
    this.listeners.set(name, (this.listeners.get(name) ?? []).filter((e) => e !== listener));
  }
  dispatch(name, event = {}) {
    for (const listener of this.listeners.get(name) ?? []) {
      listener({ target: this, preventDefault() {}, ...event });
    }
  }
  get text() {
    return [this.textContent, ...this.children.map((c) => c.text)].join(" ");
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
const byDataset = (root, key) => findAll(root, (e) => e.dataset?.[key] === "true")[0] ?? null;
const settle = async () => { await Promise.resolve(); await new Promise((r) => setTimeout(r, 0)); };

function fakePort(overrides = {}) {
  const calls = [];
  return {
    calls,
    async export() {
      calls.push(["export"]);
      return { ok: true, archive: "/state/ordax/backups/b.tar.gz", files: [{ path: "a" }, { path: "b" }] };
    },
    async inspect(archive) {
      calls.push(["inspect", archive]);
      return { ok: true, archive, files: [{ path: "a" }, { path: "b" }] };
    },
    async restore(archive) {
      calls.push(["restore", archive]);
      return { ok: true, archive };
    },
    ...overrides,
  };
}

test("export fills archive path and reports file count, restore stays locked until verified", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  const controls = mountOwnerBackupControls(root, { documentObject, port });
  const restore = byDataset(root, "ownerBackupRestore");
  assert.equal(restore.disabled, true);
  byDataset(root, "ownerBackupExport").dispatch("click");
  await settle();
  assert.deepEqual(port.calls, [["export"]]);
  assert.equal(byDataset(root, "ownerBackupArchive").value, "/state/ordax/backups/b.tar.gz");
  assert.match(root.text, /Backup criado: \/state\/ordax\/backups\/b\.tar\.gz \(2 arquivos\)/);
  // Export alone does not unlock restore: inspect first.
  assert.equal(restore.disabled, true);
  controls.destroy();
  assert.equal(root.children.length, 0);
});

test("restore requires inspect of the same archive plus explicit confirmation", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  mountOwnerBackupControls(root, { documentObject, port });
  const input = byDataset(root, "ownerBackupArchive");
  const restore = byDataset(root, "ownerBackupRestore");
  input.value = "/state/ordax/backups/b.tar.gz";
  byDataset(root, "ownerBackupInspect").dispatch("click");
  await settle();
  assert.match(root.text, /Arquivo válido: 2 arquivos/);
  assert.equal(restore.disabled, false);
  // First click only arms confirmation; nothing is restored yet.
  restore.dispatch("click");
  await settle();
  assert.deepEqual(port.calls.filter(([a]) => a === "restore"), []);
  assert.match(restore.textContent, /Confirmar restauração/);
  restore.dispatch("click");
  await settle();
  assert.deepEqual(port.calls.filter(([a]) => a === "restore"),
    [["restore", "/state/ordax/backups/b.tar.gz"]]);
  assert.match(root.text, /Backup restaurado/);
});

test("editing the archive after inspect relocks restore", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort();
  mountOwnerBackupControls(root, { documentObject, port });
  const input = byDataset(root, "ownerBackupArchive");
  const restore = byDataset(root, "ownerBackupRestore");
  input.value = "/state/a.tar.gz";
  byDataset(root, "ownerBackupInspect").dispatch("click");
  await settle();
  assert.equal(restore.disabled, false);
  input.value = "/state/other.tar.gz";
  input.dispatch("input");
  assert.equal(restore.disabled, true);
});

test("in-band ok:false and thrown reasons surface named, never as success", async () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  const port = fakePort({
    async export() { return { ok: false, errors: [{ code: "source_changed" }] }; },
    async inspect() { throw Object.assign(new Error("backup-archive-outside-state"), { reason: "backup-archive-outside-state" }); },
  });
  mountOwnerBackupControls(root, { documentObject, port });
  byDataset(root, "ownerBackupExport").dispatch("click");
  await settle();
  assert.match(root.text, /Falhou: source_changed/);
  assert.doesNotMatch(root.text, /Backup criado/);
  const input = byDataset(root, "ownerBackupArchive");
  input.value = "/etc/passwd.tar.gz";
  byDataset(root, "ownerBackupInspect").dispatch("click");
  await settle();
  assert.match(root.text, /Falhou: backup-archive-outside-state/);
  assert.equal(byDataset(root, "ownerBackupRestore").disabled, true);
});

test("no port mounts honest unavailable and disables actions", () => {
  const documentObject = createDocument();
  const root = new FakeElement(documentObject, "div");
  mountOwnerBackupControls(root, { documentObject, port: null });
  assert.match(root.text, /Backup indisponível neste host/);
  assert.equal(byDataset(root, "ownerBackupExport").disabled, true);
  assert.equal(byDataset(root, "ownerBackupInspect").disabled, true);
});

test("composition mounts the backup consumer on the owner port; labels resolve in 5 locales", async () => {
  const main = readFileSync(new URL("../system/composition/native/main.mjs", import.meta.url), "utf8");
  assert.match(main, /mountOwnerBackupControls\(slot, \{[^}]*port: ownerSystemPorts\?\.backup \?\? null/);
  const ports = createOwnerSystemPorts({ fetch: async () => ({ ok: true, json: async () => ({ ok: true }) }) });
  assert.equal(typeof ports.backup.export, "function");
  for (const locale of ["pt-BR", "en-US", "es-ES", "de-DE", "fr-FR"]) {
    await loadSurfaceLocale(locale);
    for (const id of ["ownerBackup.title", "ownerBackup.export", "ownerBackup.restoreConfirm",
      "web.shell.dock.aria", "web.shell.dock.openPinned", "shell.nav.dockState.minimized"]) {
      const text = translateSurfaceMessage(locale, id, { action: "Restaurar", app: "Arquivos", state: "minimizada" });
      assert.ok(text && text !== id, `${locale}/${id} resolves`);
      assert.doesNotMatch(text, /\{(action|app|state)\}/, `${locale}/${id} interpolates`);
    }
  }
});
