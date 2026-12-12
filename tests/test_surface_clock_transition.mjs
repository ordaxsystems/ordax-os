import assert from "node:assert/strict";
import test from "node:test";
import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";
import { resolveHomeScene } from "../system/services/surface/home-scene.mjs";

// Clock/time-zone transitions while the Surface stays open: DST spring
// forward and fall back, midnight crossing, and a regional preference
// change must all render from the absolute instant in the configured
// zone, without a reload.

const RealDate = Date;
let fakeNow = 0;
class FakeDate extends RealDate {
  constructor(...args) {
    super(...(args.length ? args : [fakeNow]));
  }
  static now() {
    return fakeNow;
  }
}

function fakeNode() {
  return {
    textContent: "",
    title: "",
    dataset: {},
    attributes: {},
    setAttribute(name, value) {
      this.attributes[name] = value;
    },
  };
}

function mountClock(initial) {
  const nodes = {
    "[data-ordax-tray-clock]": fakeNode(),
    "[data-ordax-quick-clock]": fakeNode(),
    "[data-ordax-quick-date]": fakeNode(),
    "[data-ordax-timezone]": fakeNode(),
    "[data-home-greeting]": fakeNode(),
    "[data-ordax-home-clock]": fakeNode(),
    "[data-ordax-home-date]": fakeNode(),
  };
  const root = {
    ownerDocument: {
      visibilityState: "visible",
      addEventListener() {},
      removeEventListener() {},
    },
    querySelector: (selector) => nodes[selector] ?? null,
  };
  let snapshot = { ...initial };
  const subscribers = new Set();
  const preferences = {
    schema: "ordax.preference-runtime/1",
    getSnapshot: () => ({ ...snapshot }),
    set: () => snapshot,
    subscribe(listener) {
      subscribers.add(listener);
      return () => subscribers.delete(listener);
    },
  };
  const timers = [];
  const clock = {
    setInterval: (fn, ms) => timers.push({ fn, ms }),
    clearInterval: () => {},
    setTimeout: (fn, ms) => timers.push({ fn, ms }),
    clearTimeout: () => {},
  };
  const mounted = mountDesktopClock(root, preferences, null, clock);
  return {
    nodes,
    mounted,
    tick: () => timers.at(-1).fn(),
    change(patch) {
      snapshot = { ...snapshot, ...patch };
      for (const listener of [...subscribers]) listener({ ...snapshot });
    },
  };
}

test("desktop clock crosses DST and midnight from the absolute instant", () => {
  globalThis.Date = FakeDate;
  try {
    fakeNow = RealDate.parse("2026-11-01T05:30:00Z"); // 01:30 EDT
    const view = mountClock({
      "regional.locale": "en-US",
      "regional.time-zone": "America/New_York",
    });
    const tray = view.nodes["[data-ordax-tray-clock]"];
    const date = view.nodes["[data-ordax-quick-date]"];
    assert.equal(tray.textContent, "01:30");
    assert.match(date.textContent, /November 01, 2026/);

    fakeNow = RealDate.parse("2026-11-01T06:30:00Z"); // 01:30 EST, repeated hour
    view.tick();
    assert.equal(tray.textContent, "01:30");
    assert.match(date.textContent, /November 01, 2026/);

    fakeNow = RealDate.parse("2026-03-08T06:59:00Z"); // 01:59 EST
    view.tick();
    assert.equal(tray.textContent, "01:59");
    fakeNow = RealDate.parse("2026-03-08T07:00:00Z"); // spring forward to 03:00 EDT
    view.tick();
    assert.equal(tray.textContent, "03:00");

    // Midnight crossing in the configured Brazilian zone flips the date
    // and never renders 24:xx.
    view.change({ "regional.time-zone": "America/Bahia" });
    fakeNow = RealDate.parse("2026-12-12T02:59:30Z"); // 23:59 Bahia, Dec 11
    view.tick();
    assert.equal(tray.textContent, "23:59");
    assert.match(date.textContent, /December 11, 2026/);
    fakeNow = RealDate.parse("2026-12-12T03:00:30Z"); // 00:00 Bahia, Dec 12
    view.tick();
    assert.equal(tray.textContent, "00:00");
    assert.match(date.textContent, /December 12, 2026/);
    assert.equal(
      view.nodes["[data-home-greeting]"].dataset.homeGreeting,
      "shell.home.greeting.evening",
    );
    view.mounted.destroy();
  } finally {
    globalThis.Date = RealDate;
  }
});

test("regional preference change re-renders the open clock immediately", () => {
  globalThis.Date = FakeDate;
  try {
    fakeNow = RealDate.parse("2026-12-12T03:00:30Z");
    const view = mountClock({
      "regional.locale": "en-US",
      "regional.time-zone": "America/Bahia",
    });
    const tray = view.nodes["[data-ordax-tray-clock]"];
    assert.equal(tray.textContent, "00:00");

    // No tick: the preference subscription alone must move the clock.
    view.change({ "regional.time-zone": "America/Manaus" });
    assert.equal(tray.textContent, "23:00");
    assert.equal(view.nodes["[data-ordax-timezone]"].textContent, "America/Manaus");
    assert.match(view.nodes["[data-ordax-quick-date]"].textContent, /December 11, 2026/);

    view.change({ "regional.locale": "pt-BR" });
    assert.match(view.nodes["[data-ordax-quick-date]"].textContent, /dezembro de 2026/);
    view.mounted.destroy();
  } finally {
    globalThis.Date = RealDate;
  }
});

test("greeting boundaries follow the configured zone across DST", () => {
  // 2026-03-08 spring forward in New York: 06:00 EDT is 10:00Z, not 11:00Z.
  assert.equal(
    resolveHomeScene(new RealDate("2026-03-08T09:59:00Z"), "America/New_York").greetingId,
    "shell.home.greeting.evening",
  );
  assert.equal(
    resolveHomeScene(new RealDate("2026-03-08T10:00:00Z"), "America/New_York").greetingId,
    "shell.home.greeting.morning",
  );
  // Fall back: both 01:30 readings stay evening; 06:00 EST is 11:00Z.
  assert.equal(
    resolveHomeScene(new RealDate("2026-11-01T05:30:00Z"), "America/New_York").period,
    "night",
  );
  assert.equal(
    resolveHomeScene(new RealDate("2026-11-01T06:30:00Z"), "America/New_York").period,
    "night",
  );
  assert.equal(
    resolveHomeScene(new RealDate("2026-11-01T11:00:00Z"), "America/New_York").greetingId,
    "shell.home.greeting.morning",
  );
});
