import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import {
  MAX_QUEUED_TOASTS,
  createToastQueue,
  toastDurationMs,
} from "../system/surface/workspace/components/store/presentation/toast-queue.mjs";

function harness() {
  const shown = [];
  const timers = new Map();
  let nextTimer = 1;
  let clock = 0;
  const queue = createToastQueue({
    show: (entry) => shown.push(entry),
    hide: () => shown.push(null),
    setTimer: (callback, ms) => {
      const id = nextTimer++;
      timers.set(id, { callback, at: clock + ms });
      return id;
    },
    clearTimer: (id) => timers.delete(id),
    now: () => clock,
  });
  const advance = (ms) => {
    clock += ms;
    for (const [id, timer] of [...timers]) {
      if (timer.at <= clock) { timers.delete(id); timer.callback(); }
    }
  };
  return { queue, shown, advance, tick: (ms) => { clock += ms; } };
}

test("a second toast waits instead of overwriting the one on screen", () => {
  const { queue, shown, advance } = harness();
  assert.equal(queue.notify("primeiro"), true);
  assert.equal(queue.notify("segundo"), true);
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["primeiro"]);
  advance(toastDurationMs("primeiro"));
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["primeiro", "segundo"]);
  advance(toastDurationMs("segundo"));
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["primeiro", "segundo", null]);
});

test("duplicates coalesce and the queue is bounded", () => {
  const { queue } = harness();
  queue.notify("atual");
  assert.equal(queue.notify("atual"), false);
  for (let i = 0; i < MAX_QUEUED_TOASTS; i++) assert.equal(queue.notify(`fila ${i}`), true);
  assert.equal(queue.notify("fila 0"), false);
  assert.equal(queue.notify("excesso"), false);
  assert.equal(queue.pendingCount, MAX_QUEUED_TOASTS);
  // Attention displaces the oldest queued information instead of being lost.
  assert.equal(queue.notify("falha", "attention"), true);
  assert.equal(queue.pendingCount, MAX_QUEUED_TOASTS);
});

test("hover/focus pause preserves the remaining reading time", () => {
  const { queue, shown, advance, tick } = harness();
  queue.notify("leia com calma");
  tick(4000);
  queue.pause();
  advance(60000);
  assert.equal(shown.length, 1, "paused toast must not expire");
  queue.resume();
  advance(toastDurationMs("leia com calma") - 4000 - 1);
  assert.equal(shown.length, 1);
  advance(1);
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["leia com calma", null]);
});

test("dismiss advances the queue and destroy silences it", () => {
  const { queue, shown, advance } = harness();
  queue.notify("um");
  queue.notify("dois");
  queue.dismiss();
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["um", "dois"]);
  queue.destroy();
  assert.deepEqual(shown.map((e) => e ? e.message : null), ["um", "dois", null]);
  assert.equal(queue.notify("tarde demais"), false);
  advance(60000);
  assert.equal(shown.length, 3);
});

test("attention and long messages stay longer, bounded", () => {
  assert.equal(toastDurationMs("curto"), 4200);
  assert.ok(toastDurationMs("curto", "attention") >= 7000);
  assert.ok(toastDurationMs("x".repeat(200)) > toastDurationMs("curto"));
  assert.equal(toastDurationMs("x".repeat(1000), "attention"), 10000);
});

test("notification arrivals announce by level, respecting Do Not Disturb", async () => {
  const controls = await readFile(
    new URL("../system/surface/ui/notification-center-controls.mjs", import.meta.url), "utf8");
  assert.match(controls, /data-notification-announce-polite/);
  assert.match(controls, /data-notification-announce-assertive/);
  assert.match(controls, /knownEntryIds !== null && snapshot && !snapshot\.doNotDisturb/);
  assert.match(controls, /entry\.level === "warning" \|\| entry\.level === "error"/);
  assert.match(controls, /notifications\.announcement\.one/);
  assert.match(controls, /notifications\.announcement\.many/);
  for (const path of [
    "../system/services/i18n/catalog/notifications.mjs",
    "../system/services/i18n/catalog/notifications-locales.mjs",
  ]) {
    const catalog = await readFile(new URL(path, import.meta.url), "utf8");
    const ones = catalog.match(/"notifications\.announcement\.one"/g) ?? [];
    const manys = catalog.match(/"notifications\.announcement\.many"/g) ?? [];
    assert.equal(ones.length, manys.length, path);
    assert.ok(ones.length >= 2, path);
  }
});

test("store toast pauses, dismisses and announces failures as alerts", async () => {
  const app = await readFile(new URL(
    "../system/surface/workspace/components/store/presentation/app.js", import.meta.url), "utf8");
  const template = await readFile(new URL(
    "../system/surface/workspace/components/store/presentation/template.html", import.meta.url), "utf8");
  assert.match(app, /createToastQueue/);
  assert.match(app, /'mouseenter'.*toastQueue\.pause/);
  assert.match(app, /'focusin'.*toastQueue\.pause/);
  assert.match(app, /tone==='attention'\?'alert':'status'/);
  assert.doesNotMatch(app, /toastTimer/);
  assert.match(template, /id="toast-dismiss"/);
  assert.match(template, /id="toast-message"/);
});

test("intelligence toasts dedupe by id and errors stay dismissible longer", async () => {
  const surface = await readFile(new URL(
    "../system/surface/workspace/components/intelligence/surface.tsx", import.meta.url), "utf8");
  assert.match(surface, /toast\.success\(t\('web\.aura\.surface\.toast\.copied'\), \{ id: 'intelligence-copy-result' \}\)/);
  assert.match(surface, /toast\.error\(t\('web\.aura\.surface\.toast\.copyFailed'\), \{ id: 'intelligence-copy-result', duration: 8000, closeButton: true \}\)/);
  assert.match(surface, /toast\.error\(t\('web\.aura\.surface\.toast\.pdfFailed'\), \{ id: 'intelligence-export-pdf', duration: 8000, closeButton: true \}\)/);
});
