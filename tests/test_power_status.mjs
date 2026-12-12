import assert from "node:assert/strict";
import test from "node:test";

import {
  POWER_STATUS_SCHEMA,
  assertPowerStatusPort,
  validatePowerStatusSnapshot,
} from "../system/contracts/power-status.mjs";

test("power status validates bounded battery state", () => {
  const snapshot = validatePowerStatusSnapshot({
    battery: { percent: 83, state: "discharging", serial: "must-not-cross" },
    externalPower: false,
    model: "must-not-cross",
  });
  assert.deepEqual(snapshot, {
    battery: { percent: 83, state: "discharging", minutesRemaining: null },
    externalPower: false,
    thermal: null,
  });
  assert.ok(Object.isFrozen(snapshot));
  assert.ok(Object.isFrozen(snapshot.battery));
});

test("power status supports hosts without a battery", () => {
  assert.deepEqual(
    validatePowerStatusSnapshot({ battery: null, externalPower: null }),
    { battery: null, externalPower: null, thermal: null },
  );
});

test("power status rejects invalid percent and state", () => {
  assert.throws(() =>
    validatePowerStatusSnapshot({
      battery: { percent: 101, state: "charging" },
      externalPower: true,
    }),
  );
  assert.throws(() =>
    validatePowerStatusSnapshot({
      battery: { percent: 50, state: "exploding" },
      externalPower: true,
    }),
  );
});

test("power status port remains read-only", () => {
  const port = {
    schema: POWER_STATUS_SCHEMA,
    async read() {
      return { battery: null, externalPower: null };
    },
  };
  assert.equal(assertPowerStatusPort(port), port);
  assert.equal("set" in port, false);
  assert.equal("charge" in port, false);
});

test("power status carries thermal and minutes remaining, bounded", () => {
  const snapshot = validatePowerStatusSnapshot({
    battery: { percent: 74, state: "discharging", minutesRemaining: 185 },
    externalPower: false,
    thermal: { celsius: 72.5, source: "x86_pkg_temp", serial: "no" },
  });
  assert.deepEqual(snapshot.thermal, { celsius: 72.5, source: "x86_pkg_temp" });
  assert.equal(snapshot.battery.minutesRemaining, 185);
  assert.throws(() =>
    validatePowerStatusSnapshot({
      battery: null,
      externalPower: null,
      thermal: { celsius: 999, source: "acpitz" },
    }),
  );
  assert.throws(() =>
    validatePowerStatusSnapshot({
      battery: { percent: 50, state: "charging", minutesRemaining: -1 },
      externalPower: true,
    }),
  );
});
