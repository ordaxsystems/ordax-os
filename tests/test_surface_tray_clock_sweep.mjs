import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";

const RealDate = Date;
let nowMs = RealDate.parse("2026-12-11T21:59:40Z"); // 18:59:40 America/Bahia

function withFakeDate(fn) {
  class FakeDate extends RealDate {
    constructor(...args) { super(...(args.length ? args : [nowMs])); }
    static now() { return nowMs; }
  }
  globalThis.Date = FakeDate;
  try { return fn(); } finally { globalThis.Date = RealDate; }
}

function node() {
  return {
    textContent: "",
    title: "",
    dataset: {},
    attributes: {},
    setAttribute(name, value) { this.attributes[name] = value; },
  };
}

function mount() {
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
  const root = { querySelector: (selector) => nodes[selector] ?? null };
  let snapshot = { "regional.locale": "pt-BR", "regional.time-zone": "America/Bahia" };
  const listeners = new Set();
  const preferences = Object.freeze({
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({ ...snapshot }),
    set: (id, value) => {
      snapshot = { ...snapshot, [id]: value };
      listeners.forEach((listener) => listener({ ...snapshot }));
      return { ...snapshot };
    },
    subscribe: (listener) => {
      listeners.add(listener);
      listener({ ...snapshot });
      return () => listeners.delete(listener);
    },
  });
  let tick = null;
  let cleared = false;
  // Visibility-poll contract: one-shot timeout to the next minute boundary,
  // cleared on destroy/hide — no free-running interval.
  const fakeClock = {
    setTimeout: (fn, ms) => { tick = { fn, ms }; return 7; },
    clearTimeout: () => { cleared = true; },
  };
  const clock = withFakeDate(() => mountDesktopClock(root, preferences, null, fakeClock));
  return { nodes, preferences, clock, tick: () => tick, cleared: () => cleared, listeners };
}

test("tray clock hover title belongs to the button, not the inner time", () => {
  nowMs = RealDate.parse("2026-12-11T21:59:40Z");
  const { nodes, preferences, clock } = mount();
  const button = nodes['[data-quick-panel-toggle="datetime"]'];
  const tray = nodes["[data-ordax-tray-clock]"];
  assert.equal(tray.textContent, "18:59");
  assert.equal(button.title, "America/Bahia");
  assert.equal(tray.title, "");
  withFakeDate(() => preferences.set("regional.time-zone", "America/Rio_Branco"));
  assert.equal(tray.textContent, "16:59");
  assert.equal(button.title, "America/Rio_Branco");
  assert.equal(tray.title, "");
  clock.destroy();
});

test("tray, quick panel and home agree across midnight and time-zone switch", () => {
  nowMs = RealDate.parse("2026-12-12T03:00:10Z"); // 00:00:10 Bahia, Dec 12
  const { nodes, preferences, clock, tick } = mount();
  assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "00:00");
  assert.equal(nodes["[data-ordax-quick-clock]"].textContent, "00:00");
  assert.equal(nodes["[data-ordax-home-clock]"].textContent, "00:00");
  assert.match(nodes["[data-ordax-quick-date]"].textContent, /12 de dezembro de 2026/);
  assert.equal(nodes["[data-ordax-timezone]"].textContent, "America/Bahia");
  withFakeDate(() => preferences.set("regional.time-zone", "America/Rio_Branco"));
  assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "22:00");
  assert.match(nodes["[data-ordax-quick-date]"].textContent, /11 de dezembro de 2026/);
  assert.equal(nodes["[data-ordax-timezone]"].textContent, "America/Rio_Branco");
  assert.ok(tick().ms > 0);
  clock.destroy();
});

test("datetime panel promises date and time zone, no calendar; destroy cleans up", () => {
  const shell = readFileSync(
    new URL("../system/surface/ui/desktop-shell.mjs", import.meta.url), "utf8");
  assert.match(shell, /data-quick-panel="datetime"/);
  assert.match(shell, /data-ordax-quick-date/);
  assert.match(shell, /data-ordax-timezone/);
  assert.doesNotMatch(shell, /calend[aá]rio|calendar/i);
  nowMs = RealDate.parse("2026-12-11T21:59:40Z");
  const { clock, cleared, listeners } = mount();
  clock.destroy();
  assert.equal(cleared(), true);
  assert.equal(listeners.size, 0);
});
