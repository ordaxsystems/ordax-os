import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

import { copyText, pasteText } from "../system/surface/workspace/lib/clipboard.mjs";

function fakeDocument({ execResult = true } = {}) {
  const focused = { focusCalls: 0, focus() { this.focusCalls += 1; } };
  const fields = [];
  return {
    activeElement: focused,
    focused,
    fields,
    body: { appendChild(field) { fields.push(field); } },
    createElement() {
      return {
        value: "",
        style: {},
        removed: false,
        setAttribute() {},
        select() { this.selected = true; },
        remove() { this.removed = true; },
      };
    },
    execCommand(command) {
      assert.equal(command, "copy");
      return execResult;
    },
  };
}

test("copy succeeds through the async Clipboard API when available", async () => {
  let written = null;
  const ok = await copyText("olá", {
    navigator: { clipboard: { writeText: async (text) => { written = text; } } },
    document: fakeDocument(),
  });
  assert.equal(ok, true);
  assert.equal(written, "olá");
});

test("copy falls back when the Clipboard API is absent (insecure context)", async () => {
  const doc = fakeDocument();
  const ok = await copyText("texto", { navigator: {}, document: doc });
  assert.equal(ok, true);
  assert.equal(doc.fields[0].value, "texto");
  assert.equal(doc.fields[0].removed, true);
  assert.equal(doc.focused.focusCalls, 1);
});

test("copy falls back when permission is denied, and reports total failure honestly", async () => {
  const denied = { clipboard: { writeText: async () => { throw new Error("denied"); } } };
  assert.equal(await copyText("x", { navigator: denied, document: fakeDocument() }), true);
  assert.equal(
    await copyText("x", { navigator: denied, document: fakeDocument({ execResult: false }) }),
    false,
  );
  assert.equal(await copyText("x", { navigator: {}, document: null }), false);
});

test("no Surface component touches navigator.clipboard directly", () => {
  const root = new URL("../system/surface/", import.meta.url).pathname;
  const offenders = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(mjs|tsx?|jsx?)$/.test(name) && !path.endsWith("lib/clipboard.mjs")) {
        if (readFileSync(path, "utf8").includes("navigator.clipboard")) offenders.push(path);
      }
    }
  };
  walk(root);
  assert.deepEqual(offenders, []);
});

test("paste succeeds through the async Clipboard API when available", async () => {
  assert.equal(
    await pasteText({ navigator: { clipboard: { readText: async () => "colado" } } }),
    "colado",
  );
  // An empty clipboard is a real empty string, not a failure.
  assert.equal(
    await pasteText({ navigator: { clipboard: { readText: async () => "" } } }),
    "",
  );
});

test("paste reports null honestly when the API is absent or denied", async () => {
  assert.equal(await pasteText({ navigator: {} }), null);
  assert.equal(await pasteText({ navigator: { clipboard: {} } }), null);
  const denied = { clipboard: { readText: async () => { throw new Error("denied"); } } };
  assert.equal(await pasteText({ navigator: denied }), null);
  const nonText = { clipboard: { readText: async () => 42 } };
  assert.equal(await pasteText({ navigator: nonText }), null);
});
