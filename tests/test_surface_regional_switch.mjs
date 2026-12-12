import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

// Regional switch rule: an owner that renders a received-at/timestamp time
// must resolve the live regional time zone from preferences and subscribe
// to preference changes (localization only notifies locale changes), so a
// time-zone switch re-renders open screens instead of leaving a stale hour.
const uiDir = new URL("../system/surface/ui/", import.meta.url);
const files = readdirSync(uiDir).filter((name) => name.endsWith(".mjs"));
const read = (name) => readFileSync(new URL(name, uiDir), "utf8");

// Files that render a wall-clock time from a timestamp.
const timeOwners = files.filter((name) => {
  const source = read(name);
  return /ReceivedAt\(|formatDate\(|formatTimestamp\(|formatOverviewTimestamp\(|formatActivity\(|export function mountDesktopClock/.test(source)
    && !/export function format\w*ReceivedAt/.test(source.replace(/export function format\w*ReceivedAt[\s\S]*?\n}/, ""));
});

test("every time-rendering owner resolves the live regional time zone", () => {
  assert.ok(timeOwners.length >= 8, `inventory floor: ${timeOwners.length}`);
  for (const name of timeOwners) {
    const source = read(name);
    assert.match(
      source,
      /resolveRegionalTimeZone\((preferences|preferencePort|preferenceSnapshot|snapshot)|observedTimeZone|REGIONAL_TIME_ZONE_PREFERENCE_ID|regionalTimeZone\(\)/,
      `${name} must resolve the time zone from the live preference snapshot`,
    );
    assert.doesNotMatch(
      source,
      /formatNetworkReceivedAt\([^)]*getLocale\(\)\)/,
      `${name} must not omit the time zone (formatter default pins Bahia)`,
    );
  }
});

test("every time-rendering owner re-renders on preference change", () => {
  for (const name of timeOwners) {
    const source = read(name);
    assert.match(
      source,
      /(preferences|preferencePort)\??\.subscribe\(/,
      `${name} must subscribe to preferences so a time-zone switch re-renders`,
    );
  }
});

test("network quick panel passes the observed time zone and unsubscribes", () => {
  const source = read("network-quick-panel.mjs");
  assert.match(source, /formatNetworkReceivedAt\(value, localization\.getLocale\(\), observedTimeZone\)/);
  assert.match(source, /unsubscribePreferences\?\.\(\)/);
});
