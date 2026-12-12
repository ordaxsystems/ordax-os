import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { readHomeSnapshot } from "../system/surface/ui/home-snapshot-read.mjs";
import { readHomeStatusWithDeadline } from "../system/surface/ui/home-status-read.mjs";

const read = (path) => readFileSync(new URL("../" + path, import.meta.url), "utf8");

test("hung Home status read rejects at the deadline and late settle is ignored", async () => {
  let lateResolve;
  const hung = { read: () => new Promise((resolve) => { lateResolve = resolve; }) };
  await assert.rejects(
    readHomeStatusWithDeadline(hung, (value) => value, 20),
    /deadline exceeded/,
  );
  lateResolve({ ok: true });
  await new Promise((resolve) => setTimeout(resolve, 10));
  // A fresh read after the deadline still works: the guard is not held.
  const fresh = { read: async () => ({ ok: true }) };
  assert.deepEqual(await readHomeStatusWithDeadline(fresh, (value) => value, 1000), { ok: true });
});

test("invalid Home snapshot reads fail-closed instead of throwing or freezing", () => {
  const validate = (value) => {
    if (!value || typeof value !== "object") throw new TypeError("invalid");
    return value;
  };
  assert.equal(readHomeSnapshot(null, validate), null);
  assert.equal(readHomeSnapshot({ getSnapshot: () => null }, validate), null);
  assert.equal(readHomeSnapshot({ getSnapshot: () => { throw new Error("host"); } }, validate), null);
  assert.deepEqual(readHomeSnapshot({ getSnapshot: () => ({ ok: 1 }) }, validate), { ok: 1 });
  assert.throws(() => readHomeSnapshot({}, validate), TypeError);
});

test("every Home card re-reads through the fail-closed owner; no other awaited Home action", () => {
  const owners = [
    "system/surface/ui/home-status.mjs",
    "system/surface/ui/home-space-card.mjs",
    "system/surface/ui/home-pending.mjs",
    "system/surface/ui/home-continuation.mjs",
  ];
  for (const owner of owners) {
    const source = read(owner);
    assert.match(source, /readHomeSnapshot\(/, owner);
    // No direct validated re-read that can throw inside a subscribe call.
    // (home-status updates payload validation is owned by the widgets sweep.)
    const direct = source.match(/validate\w+Snapshot\(\w+Port\.getSnapshot\(\)\)/g) ?? [];
    assert.deepEqual(direct, [], owner);
  }
  // The only awaited Home reads are the deadline-bounded status reads.
  for (const file of [
    "system/surface/ui/home-continuation.mjs",
    "system/surface/ui/home-pending.mjs",
    "system/surface/ui/home-space-card.mjs",
    "system/surface/workspace/components/central/meridian-home.tsx",
    "system/surface/workspace/components/web/home.tsx",
  ]) {
    assert.doesNotMatch(read(file), /\bawait\b|fetch\(/, file);
  }
  assert.match(read("system/surface/ui/home-status.mjs"), /readHomeStatusWithDeadline\(port, validate\)/);
});
