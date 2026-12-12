import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";

// System-clock sweep trap. The host clock is synchronized by the ntpd
// supervisor in system/surface/bin/ordax-surface (already pinned by
// tests/test_native_network_management.py); the Surface has no time port,
// no manual time setting and no copy promising either. What the Surface
// owns is honest display: the clock re-reads the system time on every
// tick, so an NTP step or manual correction shows at the next wake, and a
// time-zone preference change re-renders immediately without a tick.

function fakeNode() {
  return {
    textContent: "",
    title: "",
    dataset: {},
    attrs: {},
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
  };
}

test("desktop clock follows time-zone changes live and system-clock jumps on the next tick", () => {
  const selectors = [
    "[data-ordax-tray-clock]",
    "[data-ordax-quick-clock]",
    "[data-ordax-quick-date]",
    "[data-ordax-timezone]",
    "[data-home-greeting]",
    "[data-ordax-home-clock]",
    "[data-ordax-home-date]",
  ];
  const nodes = Object.fromEntries(selectors.map((selector) => [selector, fakeNode()]));
  const root = { querySelector: (selector) => nodes[selector] ?? null };

  let snapshot = { "regional.locale": "pt-BR", "regional.time-zone": "America/Bahia" };
  let listener = null;
  const preferences = {
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => snapshot,
    set: () => {},
    subscribe: (fn) => {
      listener = fn;
      return () => {
        listener = null;
      };
    },
  };
  let tick = null;
  let cleared = false;
  // The clock wakes through the visibility poll's one-shot timeout aligned
  // to the next minute boundary, not a free-running interval; firing the
  // captured callback re-renders and reschedules the following wake-up.
  const clock = {
    setTimeout: (fn) => {
      tick = fn;
      return 1;
    },
    clearTimeout: () => {
      cleared = true;
    },
  };

  const RealDate = Date;
  let fakeNow = new RealDate("2026-12-11T15:00:00Z").getTime();
  class FakeDate extends RealDate {
    constructor(...args) {
      super(...(args.length ? args : [fakeNow]));
    }
    static now() {
      return fakeNow;
    }
  }
  globalThis.Date = FakeDate;
  try {
    const handle = mountDesktopClock(root, preferences, null, clock);
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "12:00");
    assert.equal(nodes["[data-ordax-timezone]"].textContent, "America/Bahia");

    // Time-zone preference change: immediate, no tick required.
    snapshot = { "regional.locale": "pt-BR", "regional.time-zone": "America/Rio_Branco" };
    listener();
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "10:00");
    assert.equal(nodes["[data-ordax-timezone]"].textContent, "America/Rio_Branco");

    // System clock steps forward (NTP correction): next tick tells the truth.
    fakeNow += 3 * 3600_000;
    tick();
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "13:00");

    // System clock jumps across midnight: date and greeting follow.
    fakeNow = new RealDate("2026-12-12T04:30:00Z").getTime();
    tick();
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "23:30");
    assert.match(nodes["[data-ordax-quick-date]"].textContent, /11 de dezembro de 2026/);
    assert.equal(nodes["[data-home-greeting]"].textContent, "Boa noite.");

    handle.destroy();
    assert.equal(listener, null);
    assert.equal(cleared, true);
  } finally {
    globalThis.Date = RealDate;
  }
});

test("tray clock refreshes on resume after a suspend, without waiting for the frozen tick", () => {
  const selectors = [
    "[data-ordax-tray-clock]",
    "[data-ordax-quick-clock]",
    "[data-ordax-quick-date]",
    "[data-ordax-timezone]",
  ];
  const nodes = Object.fromEntries(selectors.map((selector) => [selector, fakeNode()]));
  // A suspend/resume (lid close) never toggles visibilityState and freezes
  // timers; the browser signals the return with a document "resume" event.
  const resumeListeners = new Set();
  const documentObject = {
    visibilityState: "visible",
    addEventListener(type, listener) {
      if (type === "resume") resumeListeners.add(listener);
    },
    removeEventListener(type, listener) {
      if (type === "resume") resumeListeners.delete(listener);
    },
  };
  const root = {
    ownerDocument: documentObject,
    querySelector: (selector) => nodes[selector] ?? null,
  };
  let tick = null;
  let scheduledMs = null;
  const clock = {
    setTimeout: (fn, ms) => {
      tick = fn;
      scheduledMs = ms;
      return 1;
    },
    clearTimeout: () => {
      tick = null;
    },
  };

  const RealDate = Date;
  let fakeNow = new RealDate("2026-12-11T15:00:00Z").getTime(); // 12:00 America/Bahia
  class FakeDate extends RealDate {
    constructor(...args) {
      super(...(args.length ? args : [fakeNow]));
    }
    static now() {
      return fakeNow;
    }
  }
  globalThis.Date = FakeDate;
  try {
    const handle = mountDesktopClock(root, null, null, clock);
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "12:00");
    const frozenTick = tick;

    // Three hours of suspend: the wall clock jumps, the pending one-shot
    // is frozen with the page and never fired.
    fakeNow += 3 * 3600_000;
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "12:00");

    // The resume signal alone must tell the truth and re-arm a wake-up
    // aligned to the next minute boundary from the new time.
    for (const listener of [...resumeListeners]) listener();
    assert.equal(nodes["[data-ordax-tray-clock]"].textContent, "15:00");
    assert.notEqual(tick, frozenTick, "a fresh wake-up replaced the frozen one");
    assert.ok(scheduledMs > 0 && scheduledMs <= 60_025);

    handle.destroy();
    assert.equal(resumeListeners.size, 0);
  } finally {
    globalThis.Date = RealDate;
  }
});

test("no Surface copy promises automatic or manual time setting without a time port", () => {
  const promise =
    /automatic time|hora autom|heure autom|automatische.{0,12}zeit|clock sync|sincronizar.{0,12}rel[óo]gio|definir a hora|ajustar a hora|set the (system )?time/i;
  const catalogDir = new URL("../system/services/i18n/", import.meta.url);
  const offenders = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const url = new URL(entry.name + (entry.isDirectory() ? "/" : ""), dir);
      if (entry.isDirectory()) walk(url);
      else if (/\.(mjs|json)$/.test(entry.name) && promise.test(readFileSync(url, "utf8"))) {
        offenders.push(entry.name);
      }
    }
  };
  walk(catalogDir);
  assert.deepEqual(offenders, []);
});

test("partial injected clock degrades to global timers instead of crashing", () => {
  const nodes = Object.fromEntries(
    ["[data-ordax-tray-clock]", "[data-ordax-quick-clock]", "[data-ordax-quick-date]", "[data-ordax-timezone]"]
      .map((selector) => [selector, fakeNode()]),
  );
  const root = { querySelector: (selector) => nodes[selector] ?? null };
  const handle = mountDesktopClock(root, null, null, {});
  assert.match(nodes["[data-ordax-tray-clock]"].textContent, /^\d{2}:\d{2}$/);
  handle.destroy();
});
