import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { createNativeFileSpace } from "../system/adapters/native/file-space.mjs";
import { MAX_FILE_IMPORT_BYTES } from "../system/contracts/file-space.mjs";

const ROOT = new URL("..", import.meta.url).pathname;

function sourceFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) out.push(...sourceFiles(path));
    else if (/\.(mjs|js|tsx|ts|jsx)$/.test(entry)) out.push(path);
  }
  return out;
}

test("no reachable Surface import/upload affordance ships unwired", () => {
  const files = [
    ...sourceFiles(join(ROOT, "system/surface/ui")),
    ...sourceFiles(join(ROOT, "system/surface/workspace")),
  ];
  assert.ok(files.length > 100, "inventory must cover the Surface");
  const banned = [
    /type\s*=\s*["']file["']/,
    /type:\s*["']file["']/,
    /\.type\s*=\s*["']file["']/,
    /\bFormData\b/,
    /\bFileReader\b/,
    /showOpenFilePicker/,
    /dataTransfer\.files/,
  ];
  for (const file of files) {
    const text = readFileSync(file, "utf8");
    for (const pattern of banned) {
      assert.doesNotMatch(text, pattern, `${file} must not add an unvalidated import path`);
    }
    // Any attach/import promise must stay disabled with honest copy until a
    // validated owner exists; an enabled one would be a dead upload button.
    for (const line of text.split("\n")) {
      if (/Anexar arquivo|>\s*Importar|['"]Importar['"]/.test(line)) {
        assert.match(line, /disabled/, `${file}: import affordance must be disabled: ${line.trim()}`);
      }
    }
  }
});

function recordingPort() {
  const calls = [];
  const windowRef = {
    fetch: async (url, options) => {
      calls.push({ url, options });
      const path = new URL(url, "http://surface.invalid").searchParams.get("path");
      return { ok: true, status: 201, json: async () => ({ path, entries: [] }) };
    },
  };
  const portPromise = createNativeFileSpace(windowRef).then((port) => {
    calls.length = 0;
    return port;
  });
  return { calls, portPromise };
}

test("native import rejects invalid name, path and oversize before sending bytes", async () => {
  const { calls, portPromise } = recordingPort();
  const port = await portPromise;
  const payload = new Uint8Array([1]);
  const oversize = new Uint8Array([1]);
  Object.defineProperty(oversize, "byteLength", { value: MAX_FILE_IMPORT_BYTES + 1 });
  const invalid = [
    ["/Documentos", "../escape.txt", payload],
    ["/Documentos", "a/b.txt", payload],
    ["/Documentos", ".ordax-trash", payload],
    ["/Documentos", "", payload],
    ["/Documentos", ".", payload],
    ["/../etc", "x.txt", payload],
    ["Documentos", "x.txt", payload],
    ["/Documentos", "grande.bin", oversize],
    ["/Documentos", "x.txt", "not-bytes"],
  ];
  for (const [path, name, bytes] of invalid) {
    await assert.rejects(() => port.importFile(path, name, bytes), TypeError, `${path} ${name}`);
  }
  assert.equal(calls.length, 0, "invalid imports must never reach the host");
});

test("native import sends a valid and an empty file exactly once", async () => {
  const { calls, portPromise } = recordingPort();
  const port = await portPromise;
  await port.importFile("/Documentos", "relatório.txt", new Uint8Array([1, 2]));
  await port.importFile("/Documentos", "vazio.txt", new Uint8Array());
  assert.equal(calls.length, 2);
  assert.match(calls[0].url, /name=relat%C3%B3rio\.txt$/);
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].options.headers["Content-Type"], "application/octet-stream");
  assert.equal(calls[1].options.body.byteLength, 0);
});
