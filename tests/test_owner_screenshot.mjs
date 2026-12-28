import assert from "node:assert/strict";
import test from "node:test";
import { mountScreenshotNotice } from "../system/composition/native/owner-screenshot.mjs";
import { createNotificationsRuntime } from "../system/services/notifications/runtime.mjs";

test("the owner is told where the picture is, or that it was not saved", () => {
  const listeners = new Map();
  const notifications = createNotificationsRuntime();
  const release = mountScreenshotNotice({
    addEventListener: (name, run) => listeners.set(name, run), removeEventListener: (name) => listeners.delete(name),
  }, notifications);
  const send = (detail) => listeners.get("ordax-browser-host")({ detail });
  send({ type: "shortcut", action: "reload" });
  send({ type: "owner-screenshot", name: "Captura 1.png" });
  send({ type: "owner-screenshot", name: null });
  const entries = [...notifications.getSnapshot().entries].sort((a, b) => a.title.localeCompare(b.title));
  assert.deepEqual(entries.map(({ level }) => level), ["warning", "success"]);
  assert.match(entries[1].message, /Captura 1\.png.*Imagens/);
  assert.deepEqual(entries[1].destination, { appId: "files", target: "/Imagens" });
  release();
  assert.equal(listeners.size, 0);
});
