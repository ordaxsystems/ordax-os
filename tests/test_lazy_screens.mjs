import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import {
  activateDeferredStylesheets,
  FIRST_RUN_STYLESHEET_HREF,
  FIRST_RUN_STYLESHEET_ID,
  loadStylesheetOnce,
  scheduleAfterFirstPaint,
} from "../system/composition/native/lazy-screens.mjs";

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), "utf8");

function fakeDocument() {
  const appended = [];
  return {
    appended,
    head: { append: (node) => appended.push(node) },
    createElement: () => {
      const listeners = new Map();
      return {
        addEventListener: (type, fn) => listeners.set(type, fn),
        fire: (type) => listeners.get(type)?.(),
        remove() { this.removed = true; appended.splice(appended.indexOf(this), 1); },
      };
    },
    getElementById: (id) => appended.find((node) => node.id === id) ?? null,
  };
}

test("stylesheet loads once per document and dedupes concurrent calls", async () => {
  const documentObject = fakeDocument();
  const first = loadStylesheetOnce(documentObject, FIRST_RUN_STYLESHEET_HREF, FIRST_RUN_STYLESHEET_ID);
  const second = loadStylesheetOnce(documentObject, FIRST_RUN_STYLESHEET_HREF, FIRST_RUN_STYLESHEET_ID);
  assert.equal(first, second);
  assert.equal(documentObject.appended.length, 1);
  assert.equal(documentObject.appended[0].href, "../../surface/ui/first-run.css");
  documentObject.appended[0].fire("load");
  assert.equal(await first, documentObject.appended[0]);
});

test("stylesheet failure is named, removes the link and allows retry", async () => {
  const documentObject = fakeDocument();
  const failing = loadStylesheetOnce(documentObject, "x.css", "x-id");
  const failedLink = documentObject.appended[0];
  failedLink.fire("error");
  await assert.rejects(failing, /stylesheet-load-failed:x-id/);
  assert.equal(failedLink.removed, true);
  assert.equal(documentObject.appended.length, 0);
  const retry = loadStylesheetOnce(documentObject, "x.css", "x-id");
  assert.equal(documentObject.appended.length, 1);
  documentObject.appended[0].fire("load");
  await retry;
  await assert.rejects(loadStylesheetOnce(null, "x.css", "x-id"), /stylesheet-unavailable:x-id/);
});

test("stylesheet load that neither loads nor errors times out named, link kept", async () => {
  const documentObject = fakeDocument();
  const hanging = loadStylesheetOnce(documentObject, "x.css", "x-id", { timeoutMs: 20 });
  await assert.rejects(hanging, /stylesheet-load-timeout:x-id/);
  // The link stays so a late arrival still applies; only the wait ends.
  assert.equal(documentObject.appended.length, 1);
  assert.equal(documentObject.appended[0].removed, undefined);
  // A retry resolves from the existing element instead of hanging again.
  assert.equal(await loadStylesheetOnce(documentObject, "x.css", "x-id", { timeoutMs: 20 }),
    documentObject.appended[0]);
});

test("scheduleAfterFirstPaint waits for paint, caps idle wait and cancels", async () => {
  const rafQueue = [];
  let idleCallback = null;
  let idleOptions = null;
  const windowObject = {
    requestAnimationFrame: (fn) => rafQueue.push(fn),
    requestIdleCallback: (fn, options) => { idleCallback = fn; idleOptions = options; return 7; },
    cancelIdleCallback: () => { idleCallback = null; },
    setTimeout,
    clearTimeout,
  };
  let ran = 0;
  scheduleAfterFirstPaint(windowObject, () => { ran += 1; });
  assert.equal(ran, 0, "must not run before first paint");
  rafQueue.shift()();
  assert.equal(idleCallback, null, "one frame is not a committed paint");
  rafQueue.shift()();
  assert.equal(idleOptions.timeout, 250);
  idleCallback();
  assert.equal(ran, 1);

  const cancel = scheduleAfterFirstPaint(windowObject, () => { ran += 1; });
  rafQueue.shift()();
  rafQueue.shift()();
  cancel();
  assert.equal(idleCallback, null, "cancel removes the idle callback");
  assert.equal(ran, 1);

  // No rAF/idle (headless/old WebKit): plain timer still runs the task.
  await new Promise((resolve) => {
    scheduleAfterFirstPaint({ setTimeout, clearTimeout }, resolve);
  });
});

test("native composition lazy-loads screens outside the first paint", async () => {
  const [main, html] = await Promise.all([
    read("system/composition/native/main.mjs"),
    read("system/composition/native/index.html"),
  ]);
  const lazyModules = [
    "account-overview-controls.mjs",
    "settings-overview-controls.mjs",
    "system-overview-controls.mjs",
    "space-switcher-controls.mjs",
    "notification-center-controls.mjs",
    "terminal-controls.mjs",
    "first-run.mjs",
    // Owner slot controls mount only inside an opened window slot.
    "owner-media-controls.mjs",
    "owner-notes-controls.mjs",
    "owner-backup-controls.mjs",
    "calendar-contacts-controls.mjs",
    "devtools-controls.mjs",
    "owner-apps-controls.mjs",
    "file-search-controls.mjs",
    "browser-vault-controls.mjs",
  ];
  for (const moduleName of lazyModules) {
    assert.doesNotMatch(
      main,
      new RegExp(`^import .*surface/ui/${moduleName.replace(".", "\\.")}`, "m"),
      `${moduleName} must not be a static (first-paint) import`,
    );
    assert.ok(
      main.includes(`import("../../surface/ui/${moduleName}")`),
      `${moduleName} loads through dynamic import`,
    );
  }
  assert.doesNotMatch(main, /^import .*store-windows\.mjs/m);
  assert.ok(main.includes('import("./store-windows.mjs")'));
  // First paint stays eager: shell, home, tray and the PIN lock.
  for (const eager of ["surface.mjs", "home-status.mjs", "local-session-lock.mjs", "boot-screen.mjs"]) {
    assert.match(main, new RegExp(`^import .*${eager.replace(".", "\\.")}`, "m"), `${eager} stays eager`);
  }
  // Deferred screens mount only after boot ready + health acknowledgement.
  const ready = main.indexOf("if (!firstRunPending) bootScreen.ready();");
  const health = main.indexOf('componentManager.setCurrentHealth("surface-shell", "healthy");');
  const scheduled = main.indexOf("scheduleAfterFirstPaint(window,");
  assert.ok(ready >= 0 && health > ready && scheduled > health);
  // First-run CSS is conditional, never a blocking stylesheet link.
  assert.doesNotMatch(html, /<link[^>]+first-run\.css/);
  assert.ok(main.includes("loadStylesheetOnce(document, FIRST_RUN_STYLESHEET_HREF"));
  assert.ok(main.includes("if (firstRun || firstRunMounting || !firstRunPending) return;"),
    "completed receipt never loads first-run code or CSS");
});

test("deferred screen CSS preloads without blocking and activates in place", async () => {
  const [main, html] = await Promise.all([
    read("system/composition/native/main.mjs"),
    read("system/composition/native/index.html"),
  ]);
  // Screens outside the first paint: preload, never a blocking sheet.
  const deferred = [
    "system.css", "terminal.css", "owner-notes.css", "owner-backup.css", "calendar-contacts.css",
    "file-search.css", "browser-vault.css", "owner-apps.css", "devtools.css",
    "account.css", "settings.css", "store.css", "journeys/settings.css",
    "journeys/styles.css", "notification-center.css",
  ];
  for (const sheet of deferred) {
    assert.match(
      html,
      new RegExp(`<link rel="preload" as="style"[^>]*data-ordax-deferred-stylesheet href="\\.\\./\\.\\./surface/ui/${sheet.replace(".", "\\.")}"`),
      `${sheet} is a deferred preload`,
    );
    assert.doesNotMatch(
      html,
      new RegExp(`<link rel="stylesheet" href="\\.\\./\\.\\./surface/ui/${sheet.replace(".", "\\.")}"`),
      `${sheet} must not block first paint`,
    );
  }
  // Sidebar/brandbar and window controls paint first: eager. The tray bell is
  // mounted by the deferred notification module, so its sheet waits with it.
  for (const sheet of ["space-switcher.css", "store-experience.css", "tokens.css", "surface.css", "boot-screen.css", "local-session-lock.css"]) {
    assert.match(
      html,
      new RegExp(`<link rel="stylesheet" href="[^"]*${sheet.replace(".", "\\.")}"`),
      `${sheet} stays a blocking first-paint sheet`,
    );
  }
  assert.ok(main.includes("activateDeferredStylesheets(document)"));
  assert.ok(main.includes("await deferredStylesheets;"),
    "deferred screens mount only after their CSS settles");

  // Activation flips rel in place (cascade position preserved), is
  // idempotent per document and reports failures by href.
  const listeners = new Map();
  const link = {
    href: "account.css",
    rel: "preload",
    sheet: null,
    addEventListener: (type, fn) => listeners.set(type, fn),
  };
  const failingListeners = new Map();
  const failing = {
    href: "store.css",
    rel: "preload",
    sheet: null,
    addEventListener: (type, fn) => failingListeners.set(type, fn),
  };
  const documentObject = {
    querySelectorAll: (selector) => {
      assert.equal(selector, "link[data-ordax-deferred-stylesheet]");
      return [link, failing];
    },
  };
  const first = activateDeferredStylesheets(documentObject);
  assert.equal(activateDeferredStylesheets(documentObject), first);
  assert.equal(link.rel, "stylesheet");
  listeners.get("load")();
  failingListeners.get("error")();
  const outcome = await first;
  assert.deepEqual(outcome.loaded, ["account.css"]);
  assert.deepEqual(outcome.failed, ["store.css"]);
  const unavailable = await activateDeferredStylesheets(null);
  assert.deepEqual(unavailable.failed, ["deferred-stylesheets-unavailable"]);
});
