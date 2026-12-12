import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";
import {
  mobileCapabilityPolicy,
  validateDevicePresence,
} from "../system/contracts/mobile-companion.mjs";

// Weather/location sweep: the Surface owns no weather port, no location
// section and no temperature-unit preference, and must never promise a
// forecast, a place or a unit it cannot show. Location exists only as a
// dormant, consent-gated mobile-companion contract with no Surface
// consumer; the only degree sign in the Surface is a fictional recipe.

const PROMISE =
  /weather|clima|temperatura|temperature|forecast|previs[aã]o do tempo|celsius|fahrenheit|geolocation|meteorolog|wetter|météo|°[cf]\b/i;

const ALLOWED = new Map([
  // Fictional Intelligence recipe example: oven temperature, not weather.
  ["system/services/i18n/catalog/web-aura.mjs", /180 °C/],
  ["system/services/i18n/catalog/web-aura-locales.mjs", /180 °C/],
]);

async function* walk(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = `${dir}/${entry.name}`;
    if (entry.isDirectory()) yield* walk(path);
    else if (/\.(mjs|tsx|ts|js)$/.test(entry.name)) yield path;
  }
}

test("no weather promise without a port in ui+workspace+catalog", async () => {
  const offenders = [];
  const allowedUsed = new Set();
  for (const base of [
    "system/surface/ui",
    "system/surface/workspace",
    "system/services/i18n/catalog",
  ]) {
    for await (const path of walk(new URL(`../${base}`, import.meta.url).pathname)) {
      const rel = path.slice(path.indexOf("system/"));
      const text = await readFile(path, "utf8");
      for (const line of text.split("\n")) {
        if (!PROMISE.test(line)) continue;
        const allowed = ALLOWED.get(rel);
        if (allowed?.test(line)) allowedUsed.add(rel);
        else offenders.push(`${rel}: ${line.trim().slice(0, 120)}`);
      }
    }
  }
  assert.deepEqual(offenders, [], "weather copy appeared without a weather port");
  assert.deepEqual([...ALLOWED.keys()].filter((rel) => !allowedUsed.has(rel)), [],
    "stale weather allowlist entry: the named line moved or vanished, update ALLOWED");
});

test("location stays a dormant consent-gated contract, no Surface consumer", async () => {
  assert.equal(mobileCapabilityPolicy("location.current").consent, "foreground-action");
  assert.equal(mobileCapabilityPolicy("location.presence").consent, "persistent-opt-in");
  const consumers = [];
  for (const base of ["system/surface/ui", "system/surface/workspace"]) {
    for await (const path of walk(new URL(`../${base}`, import.meta.url).pathname)) {
      const text = await readFile(path, "utf8");
      if (/mobile-companion|location\.current|location\.presence/.test(text)) {
        consumers.push(path.slice(path.indexOf("system/surface/")));
      }
    }
  }
  assert.deepEqual(consumers, [], "Surface consumes location without a consent surface");
});

test("device presence never carries a place without opt-in or out of range", () => {
  const base = {
    schema: "ordax.device-presence/1",
    accountId: "acct-1",
    deviceId: "device-1",
    lastSeenAt: 1765483200000,
    online: true,
  };
  // No opt-in: coordinates in the payload are dropped, never displayed
  // as if they were the current place.
  const none = validateDevicePresence({
    ...base, locationPrecision: "none", latitude: -12.97, longitude: -38.5,
  });
  assert.equal(none.latitude, null);
  assert.equal(none.longitude, null);
  // Precision without explicit opt-in is rejected, not silently shown.
  assert.throws(
    () => validateDevicePresence({
      ...base, locationPrecision: "precise", latitude: -12.97, longitude: -38.5,
      accuracyMeters: 10,
    }),
    /requires explicit opt-in/,
  );
  // Opted-in coordinates are range-validated: a wrong place cannot pass.
  assert.throws(
    () => validateDevicePresence({
      ...base, locationOptIn: true, locationPrecision: "precise",
      latitude: 91, longitude: -38.5, accuracyMeters: 10,
    }),
    /latitude is invalid/,
  );
  const optedIn = validateDevicePresence({
    ...base, locationOptIn: true, locationPrecision: "coarse",
    latitude: -12.97, longitude: -38.5, accuracyMeters: 500,
  });
  assert.equal(optedIn.latitude, -12.97);
  assert.equal(optedIn.locationPrecision, "coarse");
});
