import assert from "node:assert/strict";
import test from "node:test";

import {
  DEVICE_LOCAL_FILE_SPACE_SCOPE,
  FILE_SPACE_SCHEMA,
} from "../system/contracts/file-space.mjs";
import {
  isIgnoredFileSearchPath,
  validateFileSearchIndexEntries,
} from "../system/contracts/file-search.mjs";
import { FILE_SEARCH_STORE_SCHEMA } from "../system/contracts/file-search-store.mjs";
import { createNativeFileSearchStore } from "../system/adapters/native/file-search.mjs";
import { createFileSearchRuntime } from "../system/services/files/file-search.mjs";
import { createRecentFilesRuntime } from "../system/services/files/recent-files.mjs";
import { createProjectCatalogRuntime } from "../system/services/files/projects.mjs";
import { createAppActivationChannel } from "../system/services/apps/activation.mjs";
import { createNativeWorkspaceHostPorts } from "../system/composition/native/component-workspace-ports.mjs";

// In-memory device-local file space: { path: {kind, modifiedAt, text?} }.
function createFakeFileSpace(tree) {
  const reads = [];
  const lists = [];
  const failDirs = new Set();
  const failReads = new Set();
  const entryOf = (path) => {
    const node = tree[path];
    return {
      name: path.slice(path.lastIndexOf("/") + 1),
      kind: node.kind,
      size: node.kind === "file" ? (node.size ?? Buffer.byteLength(node.text ?? "")) : 0,
      modifiedAt: node.modifiedAt ?? 1000,
    };
  };
  const port = {
    schema: FILE_SPACE_SCHEMA,
    scope: DEVICE_LOCAL_FILE_SPACE_SCOPE,
    async list(path) {
      lists.push(path);
      if (failDirs.has(path) || !tree[path] || tree[path].kind !== "directory") {
        throw new Error(`list failed: ${path}`);
      }
      const prefix = path === "/" ? "/" : `${path}/`;
      const entries = Object.keys(tree)
        .filter((candidate) => candidate !== path && candidate.startsWith(prefix)
          && candidate.slice(prefix.length) !== ""
          && !candidate.slice(prefix.length).includes("/"))
        .map(entryOf);
      return { path, entries };
    },
    async readTextFile(path) {
      reads.push(path);
      if (failReads.has(path) || !tree[path]) throw new Error(`read failed: ${path}`);
      const text = tree[path].text ?? "";
      return { path, size: Buffer.byteLength(text), text };
    },
    async readImagePreview(path) { return { path, size: 0, mime: "image/png", bytes: new Uint8Array() }; },
    async readMediaPreview(path) { return { path, size: 0, mime: "audio/wav", bytes: new Uint8Array() }; },
    async readDocumentPreview(path) { return { path, size: 0, mime: "application/pdf", bytes: new Uint8Array() }; },
    async createDirectory(path) { return { path, entries: [] }; },
    async renameEntry(path) { return { path, entries: [] }; },
    async copyFile(_s, _n, path) { return { path, entries: [] }; },
    async moveEntry(_s, _n, path) { return { path, entries: [] }; },
    async trashEntry(path) { return { path, entries: [] }; },
    async listTrash() { return { entries: [] }; },
    async restoreTrashEntry() { return { entries: [] }; },
    async exportFile() { return true; },
    async importFile(path) { return { path, entries: [] }; },
  };
  return { port: Object.freeze(port), reads, lists, failDirs, failReads, tree };
}

function baseTree() {
  return {
    "/": { kind: "directory" },
    "/Documentos": { kind: "directory" },
    "/Documentos/relatório.txt": { kind: "file", modifiedAt: 3000, text: "Resumo do orçamento anual da família." },
    "/Documentos/notas.md": { kind: "file", modifiedAt: 2000, text: "Comprar café e revisar o orçamento.\npassword = hunter2\nLigar para a escola." },
    "/Documentos/foto.png": { kind: "file", modifiedAt: 2000, size: 4096 },
    "/Projetos": { kind: "directory" },
    "/Projetos/orcamento-app.js": { kind: "file", modifiedAt: 4000, text: "export const total = 42;" },
  };
}

test("search matches name and content, accent-insensitive, ranked, bounded", async () => {
  const fake = createFakeFileSpace(baseTree());
  const search = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });

  const results = await search.search("orcamento");
  assert.deepEqual(results.map((r) => r.path), [
    "/Projetos/orcamento-app.js", // name hit ranks above content hits
    "/Documentos/relatório.txt",
    "/Documentos/notas.md",
  ]);
  assert.equal(results[0].match, "name");
  assert.equal(results[1].match, "content");
  assert.match(results[1].snippet, /orçamento anual/);
  assert.equal(search.getSnapshot().state, "ready");
  assert.equal(search.getSnapshot().persistence, "session");

  // Multi-token AND across name+content; binary files match by name only.
  assert.deepEqual((await search.search("notas cafe")).map((r) => r.path), ["/Documentos/notas.md"]);
  assert.deepEqual((await search.search("foto")).map((r) => r.match), ["name"]);
  assert.deepEqual(await search.search("   "), []);
  assert.equal((await search.search("o", { limit: 2 })).length, 2);
  await assert.rejects(() => search.search("x".repeat(257)), /at most 256/);
});

test("secrets, caches and hidden entries are never indexed; credential lines are stripped", async () => {
  const tree = baseTree();
  Object.assign(tree, {
    "/.ssh": { kind: "directory" },
    "/.ssh/id_ed25519": { kind: "file", text: "segredo-orcamento" },
    "/Documentos/.env": { kind: "file", text: "TOKEN=segredo-orcamento" },
    "/Documentos/credentials.json": { kind: "file", text: "segredo-orcamento" },
    "/Documentos/chave.pem": { kind: "file", text: "segredo-orcamento" },
    "/cache": { kind: "directory" },
    "/cache/notas.md": { kind: "file", text: "segredo-orcamento" },
    "/Projetos/node_modules": { kind: "directory" },
    "/Projetos/node_modules/pkg.md": { kind: "file", text: "segredo-orcamento" },
    "/Documentos/chave.txt": {
      kind: "file",
      text: "-----BEGIN PRIVATE KEY-----\nsegredo-orcamento\n-----END PRIVATE KEY-----",
    },
  });
  const fake = createFakeFileSpace(tree);
  const search = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  await search.refresh();

  assert.deepEqual(await search.search("segredo-orcamento"), []);
  assert.deepEqual(await search.search("hunter2"), []); // credential line stripped
  assert.ok(!fake.reads.some((path) => /env|credential|pem|ssh|cache|node_modules/.test(path)));
  assert.equal(isIgnoredFileSearchPath("/Documentos/.env.local"), true);
  assert.equal(isIgnoredFileSearchPath("/Documentos/relatório.txt"), false);
  assert.throws(
    () => validateFileSearchIndexEntries([{
      path: "/.ssh/id_rsa", name: "id_rsa", kind: "file", size: 1, modifiedAt: 1, text: "",
    }]),
    /ignored/,
  );
});

test("index is incremental: unchanged files are not re-read, changes and deletions apply", async () => {
  const fake = createFakeFileSpace(baseTree());
  const search = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  await search.refresh();
  const firstReads = fake.reads.length;
  assert.ok(firstReads > 0);

  await search.refresh();
  assert.equal(fake.reads.length, firstReads, "no re-read of unchanged files");

  fake.tree["/Documentos/notas.md"] = {
    kind: "file", modifiedAt: 9000, text: "Agora fala de viagem para a praia.",
  };
  delete fake.tree["/Documentos/relatório.txt"];
  fake.tree["/Documentos/novo.txt"] = { kind: "file", modifiedAt: 9000, text: "documento novo" };
  await search.refresh();

  assert.deepEqual((await search.search("praia")).map((r) => r.path), ["/Documentos/notas.md"]);
  assert.deepEqual((await search.search("relatorio")).map((r) => r.path), []);
  assert.deepEqual((await search.search("novo")).map((r) => r.path), ["/Documentos/novo.txt"]);
  // Only the changed + new text files were read on the last refresh.
  assert.deepEqual(fake.reads.slice(firstReads).sort(), [
    "/Documentos/notas.md", "/Documentos/novo.txt",
  ]);
});

test("fail-soft: broken folder/file, unreachable root and failing store never break search", async () => {
  const fake = createFakeFileSpace(baseTree());
  fake.failDirs.add("/Projetos");
  fake.failReads.add("/Documentos/notas.md");
  let saveResult = false;
  const store = {
    schema: FILE_SEARCH_STORE_SCHEMA, scope: "device",
    load: () => [], save: () => saveResult,
  };
  const search = createFileSearchRuntime({ fileSpace: fake.port, store, now: () => 5000 });
  const snapshot = await search.refresh();
  assert.equal(snapshot.state, "partial");
  assert.equal(snapshot.persistence, "session"); // save failed, index still works
  assert.deepEqual((await search.search("relatorio")).map((r) => r.path),
    ["/Documentos/relatório.txt"]);
  assert.deepEqual((await search.search("notas")).map((r) => r.path),
    ["/Documentos/notas.md"]); // read failed, still name-searchable

  // Root becomes unreachable: previous index keeps serving.
  fake.failDirs.add("/");
  await search.refresh();
  assert.equal(search.getSnapshot().state, "partial");
  assert.ok((await search.search("relatorio")).length === 1);

  // Corrupt persisted payload degrades to an empty session index.
  const corrupt = createFileSearchRuntime({
    fileSpace: fake.port,
    store: { schema: FILE_SEARCH_STORE_SCHEMA, scope: "device", load: () => [{ bad: true }], save: () => true },
    now: () => 5000,
  });
  assert.equal(corrupt.getSnapshot().persistence, "session");
  assert.equal(corrupt.getSnapshot().indexedEntries, 0);
});

test("native store persists the index locally; recreation searches without rescanning", async () => {
  const records = new Map();
  const storage = {
    getItem: (key) => records.get(String(key)) ?? null,
    setItem: (key, value) => records.set(String(key), String(value)),
  };
  const fake = createFakeFileSpace(baseTree());
  const first = createFileSearchRuntime({
    fileSpace: fake.port,
    store: createNativeFileSearchStore({ localStorage: storage }),
    now: () => 5000,
  });
  await first.refresh();
  assert.equal(first.getSnapshot().persistence, "device");

  const secondFake = createFakeFileSpace(baseTree());
  const second = createFileSearchRuntime({
    fileSpace: secondFake.port,
    store: createNativeFileSearchStore({ localStorage: storage }),
    now: () => 5000,
  });
  assert.deepEqual((await second.search("orcamento")).length, 3);
  assert.equal(secondFake.reads.length, 0, "served from the persisted local index");
  await second.refresh(); // joins the background revalidation
  assert.ok(secondFake.lists.length > 0, "persisted index revalidates in background");
  assert.equal(secondFake.reads.length, 0, "revalidation re-reads nothing unchanged");

  const denied = createFileSearchRuntime({
    fileSpace: fake.port,
    store: createNativeFileSearchStore({}),
    now: () => 5000,
  });
  await denied.refresh();
  assert.equal(denied.getSnapshot().persistence, "session");

  first.clearIndex();
  assert.equal(first.getSnapshot().indexedEntries, 0);
  assert.ok(fake.tree["/Documentos/notas.md"], "clearing the index never deletes files");
});

test("bounds: entry cap truncates as partial and content budget caps indexed text", async () => {
  const fake = createFakeFileSpace(baseTree());
  const capped = createFileSearchRuntime({
    fileSpace: fake.port, now: () => 5000, maxEntries: 3,
  });
  const snapshot = await capped.refresh();
  assert.equal(snapshot.indexedEntries, 3);
  assert.equal(snapshot.truncated, true);
  assert.equal(snapshot.state, "partial");

  const shallow = createFileSearchRuntime({
    fileSpace: fake.port, now: () => 5000, contentChars: 10,
  });
  await shallow.refresh();
  assert.deepEqual(await shallow.search("familia"), []); // beyond the 10-char excerpt
  assert.ok((await shallow.search("resumo")).length >= 1);
});

test("workspace host ports expose fileSearch only when provided, validated", async () => {
  const fake = createFakeFileSpace(baseTree());
  const fileSearch = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  const base = {
    fileSpace: fake.port,
    recentFiles: createRecentFilesRuntime(),
    projects: createProjectCatalogRuntime(),
    appActivation: createAppActivationChannel(),
  };
  const without = createNativeWorkspaceHostPorts(base);
  assert.equal("fileSearch" in without, false);
  const withSearch = createNativeWorkspaceHostPorts({ ...base, fileSearch });
  assert.strictEqual(withSearch.fileSearch, fileSearch);
  assert.throws(
    () => createNativeWorkspaceHostPorts({ ...base, fileSearch: {} }),
    /compatible file-search/,
  );
});

test("store save degrades under quota instead of losing persistence", () => {
  let stored = null;
  const storage = {
    getItem: () => stored,
    setItem: (_key, value) => {
      if (value.length > 20000) {
        const error = new Error("quota");
        error.name = "QuotaExceededError";
        throw error;
      }
      stored = value;
    },
  };
  const entries = Array.from({ length: 20 }, (_, i) => ({
    path: `/nota${i}.txt`, name: `nota${i}.txt`, kind: "file",
    size: 8000, modifiedAt: 1000, text: "x".repeat(8000),
  }));
  const store = createNativeFileSearchStore({ localStorage: storage });
  assert.equal(store.save(entries), true);
  const reloaded = createNativeFileSearchStore({ localStorage: storage }).load();
  assert.equal(reloaded.length, 20);
  assert.ok(reloaded.every((entry) => entry.text.length <= 1024));
  // Even name-only failing is an honest false, never a throw.
  const full = createNativeFileSearchStore({ localStorage: {
    getItem: () => null,
    setItem: () => { throw new Error("quota"); },
  } });
  assert.equal(full.save(entries), false);
});

test("JSON/YAML credential values never enter the index or snippet", async () => {
  const tree = {
    "/": { kind: "directory" },
    "/config.json": {
      kind: "file", modifiedAt: 1000,
      text: '{"password": "segredo-json", "aws_secret_access_key": "segredo-aws", "tema": "reuniao"}',
    },
    "/app.yaml": {
      kind: "file", modifiedAt: 1000,
      text: "senha:\n  segredo-yaml\ntema: reuniao\n",
    },
  };
  const fake = createFakeFileSpace(tree);
  const search = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  await search.refresh();
  for (const secret of ["segredo-json", "segredo-aws", "segredo-yaml", "password"]) {
    assert.deepEqual(await search.search(secret), [], secret);
  }
  assert.equal((await search.search("reuniao")).length, 2);
});

test("clear during refresh does not resurrect the index; truncated listing keeps stale", async () => {
  const fake = createFakeFileSpace(baseTree());
  const search = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  const pending = search.refresh();
  search.clearIndex();
  await pending;
  assert.equal(search.getSnapshot().indexedEntries, 0);
  assert.equal(search.getSnapshot().state, "idle");

  // A scan-capped refresh lists the root incompletely: entries it never
  // reached are stale, not deletions, and must survive.
  const full = createFileSearchRuntime({ fileSpace: fake.port, now: () => 5000 });
  await full.refresh();
  const before = full.getSnapshot().indexedEntries;
  assert.ok(before > 3);
  const cappedFake = createFakeFileSpace(baseTree());
  // Seed the capped runtime from the full index via a shared store.
  let saved = null;
  const store = {
    schema: FILE_SEARCH_STORE_SCHEMA, scope: "device",
    load: () => saved ?? [], save: (entries) => { saved = entries; return true; },
  };
  const seeded = createFileSearchRuntime({ fileSpace: fake.port, store, now: () => 5000 });
  await seeded.refresh();
  const rescanned = createFileSearchRuntime({
    fileSpace: cappedFake.port, store, now: () => 6000, maxScanned: 1,
  });
  await rescanned.refresh();
  assert.equal(rescanned.getSnapshot().truncated, true);
  assert.ok(rescanned.getSnapshot().indexedEntries >= before - 1,
    "unreached entries survive a truncated rescan");
});
