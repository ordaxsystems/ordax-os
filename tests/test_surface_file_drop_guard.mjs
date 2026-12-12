import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { installFileDropGuard } from "../system/surface/ui/file-drop-guard.mjs";

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    dispatch(type, types, target = { tagName: "DIV" }) {
      const event = {
        type,
        target,
        dataTransfer: types === null ? null : { types, dropEffect: "copy" },
        defaultPrevented: false,
        preventDefault() { this.defaultPrevented = true; },
      };
      for (const fn of listeners.get(type) ?? []) fn(event);
      return event;
    },
  };
}

test("file and link drags cannot navigate the Surface away", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  for (const types of [["Files"], ["text/uri-list", "text/plain"], ["text/uri-list"]]) {
    assert.equal(target.dispatch("dragover", types).defaultPrevented, true, types.join());
    assert.equal(target.dispatch("drop", types).defaultPrevented, true, types.join());
  }
  dispose();
});

test("the cursor does not promise a copy the Surface will discard", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  assert.equal(target.dispatch("dragover", ["Files"]).dataTransfer.dropEffect, "none");
  assert.equal(target.dispatch("dragover", ["text/uri-list"]).dataTransfer.dropEffect, "none");
  dispose();
});

test("text drags and links into editable fields keep working", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  assert.equal(target.dispatch("drop", ["text/plain"]).defaultPrevented, false);
  assert.equal(target.dispatch("drop", null).defaultPrevented, false);
  const field = { tagName: "INPUT" };
  assert.equal(target.dispatch("drop", ["text/uri-list", "text/plain"], field).defaultPrevented, false);
  assert.equal(target.dispatch("drop", ["text/uri-list"], { tagName: "TEXTAREA" }).defaultPrevented, false);
  assert.equal(target.dispatch("drop", ["text/uri-list"], { tagName: "DIV", isContentEditable: true }).defaultPrevented, false);
  // A file dropped on a field is still navigation, never insertion.
  assert.equal(target.dispatch("drop", ["Files"], field).defaultPrevented, true);
  // A read-only field cannot receive the link, so the drop is blocked.
  assert.equal(target.dispatch("drop", ["text/uri-list"], { tagName: "INPUT", readOnly: true }).defaultPrevented, true);
  dispose();
});

test("dispose removes the guard and is idempotent", () => {
  const target = fakeTarget();
  const dispose = installFileDropGuard(target);
  dispose();
  dispose();
  assert.equal(target.dispatch("drop", ["Files"]).defaultPrevented, false);
  assert.equal(target.dispatch("drop", ["text/uri-list"]).defaultPrevented, false);
});

test("both composition entries install the guard before any Surface mounts", () => {
  // Boot screen, identity gate, first-run and lock all precede the mounted
  // shell; the guard belongs to the entry, not to a later mount.
  const native = readFileSync(
    new URL("../system/composition/native/main.mjs", import.meta.url), "utf8");
  assert.match(native, /installFileDropGuard\(window\)/);
  assert.ok(native.indexOf("installFileDropGuard(window)")
    < native.indexOf("async function start()"),
    "native guard installs before start()");
  const web = readFileSync(
    new URL("../system/composition/web/main.tsx", import.meta.url), "utf8");
  assert.match(web, /installFileDropGuard\(window\)/);
  assert.ok(web.indexOf("installFileDropGuard(window)")
    < web.indexOf("createRoot(compositionRoot)"),
    "web guard installs before the workspace mounts");
});
