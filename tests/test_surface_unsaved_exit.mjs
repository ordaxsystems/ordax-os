import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { createUnsavedExitGuard } from "../system/services/surface/unsaved-exit-guard.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFile(resolve(ROOT, path), "utf8");

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener(name, fn) { listeners.set(name, fn); },
    removeEventListener(name, fn) {
      if (listeners.get(name) === fn) listeners.delete(name);
    },
    fire(name) {
      const event = {
        prevented: false,
        returnValue: undefined,
        preventDefault() { this.prevented = true; },
      };
      listeners.get(name)?.(event);
      return event;
    },
    has(name) { return listeners.has(name); },
  };
}

test("guard warns only while the owner holds unsaved text", () => {
  const target = fakeTarget();
  let dirty = false;
  const guard = createUnsavedExitGuard(target, () => dirty);
  assert.equal(target.fire("beforeunload").prevented, false, "clean exit warns");
  dirty = true;
  const event = target.fire("beforeunload");
  assert.equal(event.prevented, true, "dirty exit does not warn");
  assert.equal(event.returnValue, "");
  dirty = false;
  assert.equal(target.fire("beforeunload").prevented, false, "saved exit warns");
  guard.dispose();
  assert.equal(target.has("beforeunload"), false, "dispose leaves listener");
  guard.dispose();
});

test("guard without a target is an inert no-op", () => {
  for (const target of [null, undefined, {}, { addEventListener() {} }]) {
    const guard = createUnsavedExitGuard(target, () => true);
    guard.dispose();
  }
});

test("every long-text draft owner registers the single guard", async () => {
  const owners = [
    "system/surface/ui/memory-review-controls.mjs",
    "system/surface/ui/account-overview-controls.mjs",
    "system/surface/workspace/components/intelligence/aura-content.tsx",
    "system/surface/workspace/components/intelligence/session.tsx",
  ];
  for (const owner of owners) {
    const source = await read(owner);
    assert.match(
      source,
      /createUnsavedExitGuard\(/,
      `${owner} does not register the unsaved-exit guard`,
    );
    assert.doesNotMatch(
      source,
      /addEventListener\(["']beforeunload["']/,
      `${owner} bypasses the guard owner`,
    );
  }
});

test("memory drafts survive re-renders and clear only on success", async () => {
  const source = await read("system/surface/ui/memory-review-controls.mjs");
  for (const marker of [
    "const createDrafts = new Map()",
    "const editDrafts = new Map()",
    "createDrafts.get(snapshot.selectedOwner.key)",
    "createDrafts.set(ownerKey, target.value)",
    "editDrafts.set(editKey(ownerKey, id)",
    "() => createDrafts.delete(ownerKey)",
    "() => editDrafts.delete(editKey(ownerKey, id))",
    "unsavedExitGuard.dispose()",
  ]) {
    assert.equal(source.includes(marker), true, `missing draft marker: ${marker}`);
  }
});
