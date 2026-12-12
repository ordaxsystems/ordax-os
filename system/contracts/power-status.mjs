export const POWER_STATUS_SCHEMA = "ordax.power-status/1";

const BATTERY_STATES = new Set([
  "charging",
  "discharging",
  "full",
  "not-charging",
  "unknown",
]);

function validateMinutesRemaining(value) {
  if (value === null || value === undefined) return null;
  if (!Number.isInteger(value) || value < 0 || value > 7 * 24 * 60) {
    throw new TypeError(
      "Power status battery minutesRemaining must be null or an integer up to one week",
    );
  }
  return value;
}

function validateBattery(value) {
  if (value === null) return null;
  if (!value || typeof value !== "object") {
    throw new TypeError("Power status battery must be null or an object");
  }
  if (!Number.isInteger(value.percent) || value.percent < 0 || value.percent > 100) {
    throw new TypeError("Power status battery percent must be an integer from 0 to 100");
  }
  if (!BATTERY_STATES.has(value.state)) {
    throw new TypeError("Power status battery state is invalid");
  }
  return Object.freeze({
    percent: value.percent,
    state: value.state,
    minutesRemaining: validateMinutesRemaining(value.minutesRemaining),
  });
}

function validateThermal(value) {
  if (value === null || value === undefined) return null;
  if (!value || typeof value !== "object") {
    throw new TypeError("Power status thermal must be null or an object");
  }
  if (
    typeof value.celsius !== "number" ||
    !Number.isFinite(value.celsius) ||
    value.celsius < -40 ||
    value.celsius > 150
  ) {
    throw new TypeError("Power status thermal celsius is out of range");
  }
  if (
    typeof value.source !== "string" ||
    !/^[a-z0-9][a-z0-9_.-]{0,31}$/.test(value.source)
  ) {
    throw new TypeError("Power status thermal source is invalid");
  }
  return Object.freeze({
    celsius: value.celsius,
    source: value.source,
  });
}

export function validatePowerStatusSnapshot(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("Power status snapshot must be an object");
  }
  const externalPower =
    value.externalPower === null || typeof value.externalPower === "boolean"
      ? value.externalPower
      : null;
  return Object.freeze({
    battery: validateBattery(value.battery ?? null),
    externalPower,
    thermal: validateThermal(value.thermal),
  });
}

export function assertPowerStatusPort(port) {
  if (!port || typeof port !== "object" || port.schema !== POWER_STATUS_SCHEMA) {
    throw new TypeError("A compatible power-status port is required");
  }
  if (typeof port.read !== "function") {
    throw new TypeError("Power-status port must implement read()");
  }
  return port;
}
