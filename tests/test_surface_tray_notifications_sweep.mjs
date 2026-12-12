import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { validateNotificationsSnapshot } from "../system/contracts/notifications.mjs";

const controls = await import("../system/surface/ui/notification-center-controls.mjs");
const reached = controls.notificationActionReachedEndState;

const entry = (id, read, createdAt) => ({
  id,
  sourceId: "system-updates",
  level: "info",
  title: `T${id}`,
  message: "M",
  destination: null,
  createdAt,
  read,
});
const snapshot = (entries, extra = {}) => validateNotificationsSnapshot({
  persistence: "session",
  policyPersistence: "session",
  doNotDisturb: false,
  disabledSources: [],
  entries,
  ...extra,
});

test("tray notifications: the painted count is derived from the entries, never forged", () => {
  const forged = snapshot([entry("a", false, 2000), entry("b", true, 1000)], { unreadCount: 99 });
  assert.equal(forged.unreadCount, 1);
  assert.throws(() => validateNotificationsSnapshot(null), /snapshot must be an object/);
});

test("tray notifications: a silent no-op never reaches the requested end state", () => {
  assert.equal(typeof reached, "function");
  const before = snapshot([entry("a", false, 2000), entry("b", true, 1000)]);
  // Lying host: every action resolves with the snapshot unchanged.
  assert.equal(reached(before, { kind: "clear-read" }, before), false);
  assert.equal(reached(before, { kind: "mark-all-read" }, before), false);
  assert.equal(reached(before, { kind: "dismiss", id: "a" }, before), false);
  assert.equal(reached(before, { kind: "mark-read", id: "a" }, before), false);
  assert.equal(reached(before, { kind: "do-not-disturb", value: true }, before), false);
  assert.equal(reached(before, { kind: "clear-read" }, null), false);
});

test("tray notifications: honest end states pass, scoped to pre-click entries", () => {
  assert.equal(typeof reached, "function");
  const before = snapshot([entry("a", false, 2000), entry("b", true, 1000)]);
  assert.equal(
    reached(before, { kind: "clear-read" }, snapshot([entry("a", false, 2000)])),
    true,
  );
  // A read entry arriving during clear does not fail the action.
  assert.equal(
    reached(before, { kind: "clear-read" },
      snapshot([entry("c", true, 3000), entry("a", false, 2000)])),
    true,
  );
  assert.equal(
    reached(before, { kind: "mark-all-read" },
      snapshot([entry("a", true, 2000), entry("b", true, 1000)])),
    true,
  );
  assert.equal(
    reached(before, { kind: "dismiss", id: "a" }, snapshot([entry("b", true, 1000)])),
    true,
  );
  assert.equal(
    reached(before, { kind: "mark-read", id: "a" },
      snapshot([entry("a", true, 2000), entry("b", true, 1000)])),
    true,
  );
  assert.equal(
    reached(before, { kind: "do-not-disturb", value: true },
      snapshot(before.entries, { doNotDisturb: true })),
    true,
  );
});

test("tray notifications: render validates, opening re-reads, clicks verify end state", async () => {
  const source = await readFile(
    new URL("../system/surface/ui/notification-center-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.match(source, /validateNotificationsSnapshot\(center\.getSnapshot\(\)\)/);
  assert.match(source, /ordax:quick-panel-open", onOpen/);
  assert.match(source, /view\.refresh\(\)/);
  assert.match(source, /notificationActionReachedEndState\(before, action, snapshot\)/);
  assert.match(source, /notifications\.action\.failed/);
});
