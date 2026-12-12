import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import { ensureStylesheetsLoaded } from "../system/surface/ui/stylesheet-load.mjs";

class FakeLink {
  constructor(href, sheet = null) {
    this.href = href;
    this.sheet = sheet;
    this.rel = "";
    this.media = "";
    this.disabled = false;
    this.listeners = new Map();
    this.removed = false;
    this.insertedAfter = null;
  }
  addEventListener(type, fn) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  removeEventListener(type, fn) {
    this.listeners.set(type, (this.listeners.get(type) ?? []).filter((f) => f !== fn));
  }
  emit(type) {
    for (const fn of this.listeners.get(type) ?? []) fn();
  }
  after(node) {
    this.insertedAfter = node;
    node.onInsert?.(node);
  }
  remove() {
    this.removed = true;
  }
}

function fixture(links, onInsert) {
  return {
    querySelectorAll: () => links,
    createElement: () => {
      const link = new FakeLink("");
      link.onInsert = onInsert;
      return link;
    },
  };
}

test("loaded sheets settle without retry", async () => {
  const links = [new FakeLink("a.css", {}), new FakeLink("b.css", {})];
  const result = await ensureStylesheetsLoaded(fixture(links, () => assert.fail("no retry")));
  assert.deepEqual(result.loaded, ["a.css", "b.css"]);
  assert.deepEqual(result.failed, []);
});

test("failed sheet retries once in cascade position and recovers", async () => {
  const broken = new FakeLink("tokens.css");
  const result = await ensureStylesheetsLoaded(fixture([broken], (replacement) => {
    assert.equal(broken.insertedAfter, replacement);
    assert.equal(replacement.href, "tokens.css");
    queueMicrotask(() => replacement.emit("load"));
  }));
  assert.deepEqual(result.loaded, ["tokens.css"]);
  assert.deepEqual(result.failed, []);
  assert.equal(broken.removed, true);
});

test("sheet failing the retry is reported by href, never silently mounted", async () => {
  const broken = new FakeLink("first-run.css");
  const result = await ensureStylesheetsLoaded(fixture([broken], (replacement) => {
    queueMicrotask(() => replacement.emit("error"));
  }));
  assert.deepEqual(result.loaded, []);
  assert.deepEqual(result.failed, ["first-run.css"]);
});

test("inventory: every link-loading composition settles sheets through the owner", () => {
  const compositions = [
    "system/composition/native/index.html",
    "system/composition/web/store-preview/index.html",
  ];
  for (const path of compositions) {
    assert.match(readFileSync(path, "utf8"), /rel="stylesheet"/, path);
  }
  const native = readFileSync("system/composition/native/main.mjs", "utf8");
  assert.match(native, /ensureStylesheetsLoaded\(document\)/);
  assert.match(native, /stylesheet failed to load/);
  const preview = readFileSync("system/composition/web/store-preview/app.js", "utf8");
  assert.match(preview, /ensureStylesheetsLoaded\(document\)/);
  // Critical boot fallback: fail() covers inline only when the linked
  // sheets did not, so the failure itself stays readable (no <style> in
  // either host — SSOT pin in the UI contract tests).
  const boot = readFileSync("system/surface/ui/boot-screen.mjs", "utf8");
  assert.match(boot, /getComputedStyle\(element\)\.position !== "fixed"/);
  // No second owner: only stylesheet-load.mjs inspects link.sheet.
  const owners = readdirSync("system/surface/ui")
    .filter((name) => name.endsWith(".mjs"))
    .filter((name) => readFileSync(`system/surface/ui/${name}`, "utf8").includes(".sheet"));
  assert.deepEqual(owners, ["stylesheet-load.mjs"]);
});
