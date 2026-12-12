import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { installFileDropGuard } from "../system/surface/ui/file-drop-guard.mjs";

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    dispatch(type, types) {
      const event = {
        type,
        target: { tagName: "DIV" },
        dataTransfer: types === null ? null : { types, dropEffect: "copy" },
        defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; },
      };
      for (const fn of listeners.get(type) ?? []) fn(event);
      return event;
    },
  };
}

test("file drags are blocked so the browser cannot navigate to the file", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  assert.equal(target.dispatch("dragover", ["Files"]).defaultPrevented, true);
  assert.equal(target.dispatch("drop", ["Files"]).defaultPrevented, true);
  dispose();
});

test("text drags and non-drag events keep working", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  assert.equal(target.dispatch("dragover", ["text/plain"]).defaultPrevented, false);
  assert.equal(target.dispatch("drop", ["text/plain"]).defaultPrevented, false);
  assert.equal(target.dispatch("drop", null).defaultPrevented, false);
  dispose();
});

test("dispose removes the guard and is idempotent", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  dispose();
  dispose();
  assert.equal(target.dispatch("drop", ["Files"]).defaultPrevented, false);
});

test("both composition entries install the guard and clipboard access is guarded", () => {
  // Superseded locations: the guard now installs at both composition
  // entries, before boot/identity/first-run screens mount — earlier than
  // the surface/central mounts the original patch used — so a second
  // install inside those shells would only duplicate listeners.
  for (const entry of [
    "../system/composition/native/main.mjs",
    "../system/composition/web/main.tsx",
  ]) {
    const source = readFileSync(new URL(entry, import.meta.url), "utf8");
    assert.match(source, /installFileDropGuard\(window\)/, entry);
  }
  const web = readFileSync(
    new URL("../system/composition/web/main.tsx", import.meta.url), "utf8");
  assert.match(web, /disposeFileDropGuard\(\)/);
  // No unguarded clipboard write anywhere in the workspace: clipboard is
  // undefined outside secure contexts and the raw call throws synchronously
  // with no failure feedback. Writes go through the copyText owner
  // (workspace/lib/clipboard.mjs), which never throws.
  const workspace = new URL("../system/surface/workspace/", import.meta.url);
  const stack = [workspace];
  while (stack.length) {
    const dir = stack.pop();
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const url = new URL(entry.name + (entry.isDirectory() ? "/" : ""), dir);
      if (entry.isDirectory()) stack.push(url);
      else if (/\.(tsx|ts|mjs)$/.test(entry.name)) {
        assert.doesNotMatch(readFileSync(url, "utf8"), /navigator\.clipboard\.writeText/,
          `${entry.name} writes to the clipboard without an availability guard`);
      }
    }
  }
});
