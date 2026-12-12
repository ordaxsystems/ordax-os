import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";
import { mountSystemTrayQuickPanels } from "../system/surface/ui/system-tray-quick-panels.mjs";
import { selectDockWindowForApp } from "../system/services/surface/dock-navigation.mjs";
import { createVisibilityPoll } from "../system/services/surface/visibility-poll.mjs";

class FakeElement {
  constructor(dataset = {}) {
    this.dataset = dataset;
    this.hidden = false;
    this.disabled = false;
    this.isConnected = true;
    this.children = [];
    this.attributes = {};
    this.ownerDocument = { activeElement: null };
  }
  setAttribute(name, value) { this.attributes[name] = value; }
  getAttribute(name) { return this.attributes[name] ?? null; }
  closest(selector) {
    if (selector === "[data-quick-panel-toggle]" && this.dataset.quickPanelToggle) return this;
    if (selector === "[data-quick-panel]" && this.dataset.quickPanel) return this;
    if (selector === "[hidden]" && this.hidden) return this;
    return null;
  }
  contains(node) { return node === this || this.children.includes(node); }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  dispatchEvent(event) { this.lastEvent = event.type; return true; }
  focus() { this.focused = true; }
}
globalThis.Element = FakeElement;
globalThis.HTMLElement = FakeElement;

test("quick panels resolve lazy panels/triggers live (notification bell opens)", () => {
  const networkPanel = new FakeElement({ quickPanel: "network" });
  networkPanel.hidden = true;
  const networkTrigger = new FakeElement({ quickPanelToggle: "network" });
  const panels = [networkPanel];
  const triggers = [networkTrigger];
  const listeners = {};
  const root = new FakeElement();
  root.ownerDocument = { activeElement: null };
  root.querySelectorAll = (selector) =>
    selector === "[data-quick-panel]" ? [...panels] : [...triggers];
  root.addEventListener = (type, fn) => { listeners[type] = fn; };
  root.removeEventListener = () => {};
  root.querySelector = () => null;
  root.contains = () => true;

  const controls = mountSystemTrayQuickPanels(root);
  // Notification center mounts after first paint, after this controller.
  const notifPanel = new FakeElement({ quickPanel: "notifications" });
  notifPanel.hidden = true;
  const bell = new FakeElement({ quickPanelToggle: "notifications" });
  panels.push(notifPanel);
  triggers.push(bell);

  listeners.click({ target: bell, preventDefault() {} });
  assert.equal(notifPanel.hidden, false, "lazy notification panel opens");
  assert.equal(bell.attributes["aria-expanded"], "true");
  assert.equal(bell.attributes["aria-haspopup"], "dialog");
  listeners.click({ target: bell, preventDefault() {} });
  assert.equal(notifPanel.hidden, true);
  assert.equal(bell.attributes["aria-expanded"], "false");
  controls.destroy();
});

test("tray clock degrades invalid regional preference to defaults, never throws", () => {
  const node = () => ({
    textContent: "", title: "", dataset: {}, attributes: {},
    setAttribute(name, value) { this.attributes[name] = value; },
  });
  const nodes = {
    "[data-ordax-tray-clock]": node(),
    '[data-quick-panel-toggle="datetime"]': node(),
    "[data-ordax-quick-clock]": node(),
    "[data-ordax-quick-date]": node(),
    "[data-ordax-timezone]": node(),
    "[data-home-greeting]": node(),
    "[data-ordax-home-clock]": node(),
    "[data-ordax-home-date]": node(),
  };
  const root = { querySelector: (s) => nodes[s] ?? null };
  let snapshot = { "regional.locale": "xx-Invalid!", "regional.time-zone": "Mars/Olympus" };
  const listeners = new Set();
  const preferences = Object.freeze({
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({ ...snapshot }),
    set: (id, value) => { snapshot = { ...snapshot, [id]: value }; return { ...snapshot }; },
    subscribe: (listener) => {
      listeners.add(listener);
      listener({ ...snapshot });
      return () => listeners.delete(listener);
    },
  });
  let tick = null;
  const clock = mountDesktopClock(root, preferences, null, {
    setTimeout: (fn, ms) => { tick = { fn, ms }; return 1; },
    clearTimeout: () => {},
  });
  assert.match(nodes["[data-ordax-tray-clock]"].textContent, /^\d{2}:\d{2}$/);
  assert.equal(nodes["[data-ordax-timezone]"].textContent, "America/Bahia");
  // Next minute tick with the same bad preference still renders.
  tick.fn();
  assert.match(nodes["[data-ordax-tray-clock]"].textContent, /^\d{2}:\d{2}$/);
  clock.destroy();
});

test("visibility poll reschedules after a throwing task", () => {
  const timers = new Map();
  let nextId = 1;
  let runs = 0;
  const poll = createVisibilityPoll({
    documentObject: null,
    nextDelayMs: () => 1000,
    task: () => { runs++; if (runs === 2) throw new Error("boom"); },
    setTimeoutFn: (fn, ms) => { const id = nextId++; timers.set(id, fn); return id; },
    clearTimeoutFn: (id) => timers.delete(id),
  });
  assert.equal(runs, 1);
  assert.equal(timers.size, 1);
  const [first] = [...timers.values()];
  timers.clear();
  assert.throws(() => first(), /boom/);
  assert.equal(timers.size, 1, "poll rescheduled despite the throw");
  const [second] = [...timers.values()];
  second();
  assert.equal(runs, 3);
  poll.destroy();
});

test("pinned dock button represents the active window, else earliest placed", () => {
  const windows = [
    { id: "w2", appId: "files", minimized: true, placementOrdinal: 1 },
    { id: "w1", appId: "files", minimized: false, placementOrdinal: 2 },
    { id: "w3", appId: "notes", minimized: false, placementOrdinal: 3 },
  ];
  assert.equal(selectDockWindowForApp(windows, "files", "w1").id, "w1");
  assert.equal(selectDockWindowForApp(windows, "files", "w3").id, "w2");
  assert.equal(selectDockWindowForApp(windows, "missing", null), null);
});

test("notification badge caps at 99+ while aria label keeps the exact count", () => {
  const source = readFileSync(
    new URL("../system/surface/ui/notification-center-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.match(source, /unread > 99 \? "99\+" : String\(unread\)/);
  assert.match(source, /trayAriaLabel\(snapshot, t\)/);
});
