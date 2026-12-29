export const RESOURCE_STATUS_SCHEMA = "ordax.resource-status/1";

const KINDS = new Set(["system", "page", "program"]);
const MAX_CONSUMERS = 16;

function count(value, field, limit = Number.MAX_SAFE_INTEGER) {
  if (!Number.isSafeInteger(value) || value < 0 || value > limit) {
    throw new TypeError(`Resource status ${field} is out of range`);
  }
  return value;
}

function consumer(value) {
  if (!KINDS.has(value?.kind)) throw new TypeError("Resource consumer kind is invalid");
  const { id = null, name = null } = value;
  if (id !== null && !/^\d{1,10}:\d{1,20}$/.test(id)) throw new TypeError("Resource consumer id is invalid");
  if (value.kind === "system" && id !== null) throw new TypeError("The system itself can never be closed");
  if (name !== null && (typeof name !== "string" || name.length === 0 || name.length > 80)) {
    throw new TypeError("Resource consumer name is invalid");
  }
  return Object.freeze({
    id, kind: value.kind, name,
    bytes: count(value.bytes, "consumer bytes"),
    processorPercent: count(value.processorPercent, "consumer processorPercent", 100),
  });
}

export function validateResourceStatus(value) {
  if (value?.schema !== RESOURCE_STATUS_SCHEMA) throw new TypeError("Resource status is incompatible");
  if (!Array.isArray(value.consumers) || value.consumers.length > MAX_CONSUMERS) {
    throw new TypeError("Resource status consumers must be a short list");
  }
  const status = {
    schema: RESOURCE_STATUS_SCHEMA,
    memoryTotalBytes: count(value.memoryTotalBytes, "memoryTotalBytes"),
    memoryAvailableBytes: count(value.memoryAvailableBytes, "memoryAvailableBytes"),
    storageTotalBytes: count(value.storageTotalBytes, "storageTotalBytes"),
    storageFreeBytes: count(value.storageFreeBytes, "storageFreeBytes"),
    processorPercent: count(value.processorPercent, "processorPercent", 100),
    temperatureCelsius: value.temperatureCelsius == null ? null : count(value.temperatureCelsius, "temperatureCelsius", 200),
    consumers: Object.freeze(value.consumers.map(consumer)),
  };
  if (status.memoryTotalBytes === 0 || status.memoryAvailableBytes > status.memoryTotalBytes
    || status.storageFreeBytes > status.storageTotalBytes) {
    throw new TypeError("Resource status totals are inconsistent");
  }
  return Object.freeze(status);
}

export function assertResourceStatusPort(port) {
  if (port?.schema !== RESOURCE_STATUS_SCHEMA || typeof port.read !== "function" || typeof port.close !== "function") {
    throw new TypeError("A compatible resource-status port is required");
  }
  return port;
}
