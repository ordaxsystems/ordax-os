import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { mountDesktopClock } from "../system/surface/ui/desktop-shell.mjs";
import { formatNetworkReceivedAt } from "../system/surface/ui/network-tray-controls.mjs";

// The tray/home clock shows HH:MM. A free-running interval mounted at an
// arbitrary second flips the displayed minute late (up to the whole
// interval after the real minute turns). The clock must schedule its wake-up
// on the next minute boundary instead.
test("desktop clock wakes on the next minute boundary, not a free interval", () => {
  const node = () => ({
    textContent: "",
    title: "",
    dataset: {},
    setAttribute() {},
  });
  const nodes = {
    "[data-ordax-tray-clock]": node(),
    "[data-ordax-quick-clock]": node(),
    "[data-ordax-quick-date]": node(),
    "[data-ordax-timezone]": node(),
  };
  const root = { querySelector: (selector) => nodes[selector] ?? null };
  const scheduled = [];
  const cleared = [];
  const clock = {
    setInterval: (fn, ms) => { scheduled.push({ kind: "interval", fn, ms }); return 1; },
    clearInterval: (id) => cleared.push(id),
    setTimeout: (fn, ms) => { scheduled.push({ kind: "timeout", fn, ms }); return 2; },
    clearTimeout: (id) => cleared.push(id),
  };
  const before = Date.now();
  const mounted = mountDesktopClock(root, null, null, clock);
  const after = Date.now();
  assert.equal(scheduled.length, 1);
  assert.equal(scheduled[0].kind, "timeout");
  // Delay lands just past the next epoch-minute boundary (all modern zones
  // are minute-aligned), never a whole extra minute late.
  const earliest = 60_000 - (after % 60_000);
  const latest = 60_000 - (before % 60_000) + 1_000;
  assert.ok(
    scheduled[0].ms >= earliest && scheduled[0].ms <= latest,
    `delay ${scheduled[0].ms} not aligned to next minute (${earliest}..${latest})`,
  );
  // Firing the wake-up re-renders and reschedules on the following boundary.
  scheduled[0].fn();
  assert.equal(scheduled.length, 2);
  assert.equal(scheduled[1].kind, "timeout");
  mounted.destroy();
  assert.deepEqual(cleared, [2]);
});

// A finite-but-out-of-Date-range timestamp used to reach Intl and throw
// RangeError, breaking the render that displayed it. Formatters must report
// "unknown" (null) instead.
test("received-at formatting rejects out-of-range timestamps instead of throwing", () => {
  assert.equal(formatNetworkReceivedAt(Number.MAX_SAFE_INTEGER), null);
  assert.equal(formatNetworkReceivedAt(1e20), null);
  assert.equal(formatNetworkReceivedAt(Number.NaN), null);
  assert.equal(formatNetworkReceivedAt(null), null);
  assert.match(formatNetworkReceivedAt(Date.UTC(2026, 0, 1, 12, 0, 0)), /^\d{2}:\d{2}:\d{2}$/);
});

// Every surface formatter that takes an epoch/ISO value guards the Date
// range before Intl, and no clock free-runs on a minute-scale interval.
test("timestamp formatters guard invalid dates and clocks stay boundary-aligned", () => {
  const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
  const guarded = [
    "../system/surface/ui/network-tray-controls.mjs",
    "../system/surface/ui/settings-overview-controls.mjs",
    "../system/surface/ui/system-overview-controls.mjs",
    "../system/surface/ui/home-continuation.mjs",
    "../system/surface/ui/notification-center-controls.mjs",
  ];
  for (const path of guarded) {
    assert.match(read(path), /Number\.isNaN\(date\.getTime\(\)\)/, path);
  }
  const shell = read("../system/surface/ui/desktop-shell.mjs");
  assert.doesNotMatch(shell, /setInterval\(render/);
  const meridian = read("../system/surface/workspace/components/central/meridian-home.tsx");
  assert.doesNotMatch(meridian, /setInterval\(\(\)=>setNow/);
});
