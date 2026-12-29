export const SYSTEM_METRICS_SCHEMA = "ordax.system-metrics/1";

function nonNegativeInteger(value, field) {
  if (!Number.isSafeInteger(value) || value < 0) {
    throw new TypeError(`System metrics ${field} must be a non-negative safe integer`);
  }
  return value;
}

// Hosts add these when the machine can answer; older hosts leave them out.
function optionalInteger(value, field, limit) {
  if (value === undefined || value === null) return null;
  if (nonNegativeInteger(value, field) > limit) throw new TypeError(`System metrics ${field} is out of range`);
  return value;
}

function optionalText(value, field) {
  if (value === undefined || value === null) return null;
  if (typeof value !== "string" || value.length === 0 || value.length > 120) {
    throw new TypeError(`System metrics ${field} must be a short text`);
  }
  return value;
}

function userFolders(value) {
  if (value === undefined) return Object.freeze([]);
  if (!Array.isArray(value) || value.length > 64) throw new TypeError("System metrics userFolders must be a short list");
  return Object.freeze(value.map((folder) => Object.freeze({
    name: optionalText(folder?.name ?? "", "userFolders name"),
    bytes: nonNegativeInteger(folder?.bytes, "userFolders bytes"),
  })));
}

export function validateSystemMetricsSnapshot(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("System metrics snapshot must be an object");
  }

  const snapshot = {
    uptimeSeconds: nonNegativeInteger(value.uptimeSeconds, "uptimeSeconds"),
    memoryTotalBytes: nonNegativeInteger(value.memoryTotalBytes, "memoryTotalBytes"),
    memoryAvailableBytes: nonNegativeInteger(value.memoryAvailableBytes, "memoryAvailableBytes"),
    userStorageTotalBytes: nonNegativeInteger(value.userStorageTotalBytes, "userStorageTotalBytes"),
    userStorageFreeBytes: nonNegativeInteger(value.userStorageFreeBytes, "userStorageFreeBytes"),
    processorLoadPercent: optionalInteger(value.processorLoadPercent, "processorLoadPercent", 100),
    temperatureCelsius: optionalInteger(value.temperatureCelsius, "temperatureCelsius", 200),
    machine: Object.freeze({
      model: optionalText(value.machine?.model, "machine model"),
      processor: optionalText(value.machine?.processor, "machine processor"),
    }),
    userFolders: userFolders(value.userFolders),
  };

  if (snapshot.memoryAvailableBytes > snapshot.memoryTotalBytes) {
    throw new TypeError("System metrics available memory cannot exceed total memory");
  }
  if (snapshot.userStorageFreeBytes > snapshot.userStorageTotalBytes) {
    throw new TypeError("System metrics free user storage cannot exceed total user storage");
  }

  return Object.freeze(snapshot);
}

export function assertSystemMetricsPort(port) {
  if (!port || typeof port !== "object" || port.schema !== SYSTEM_METRICS_SCHEMA) {
    throw new TypeError("A compatible system-metrics port is required");
  }
  if (typeof port.read !== "function") {
    throw new TypeError("System-metrics port must implement read()");
  }
  return port;
}
