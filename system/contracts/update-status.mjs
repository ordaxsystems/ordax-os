export const UPDATE_STATUS_SCHEMA = "ordax.update-status/1";

const UPDATE_PHASES = new Set([
  "idle",
  "checking",
  "fetching",
  "validating",
  "activating",
  "restart-required",
  "health-wait",
  "waiting-pause",
  "rollback",
  "blocked",
  "error",
]);

const UPDATE_TRANSPORTS = new Set(["git-main", "official-signed-release-channel", "unavailable"]);

const REMOTE_CHECK_REASONS = new Set([
  "dns",
  "tls",
  "repository-not-found",
  "rate-limited",
  "auth",
  "http-error",
  "timeout",
  "connectivity",
  "transport",
  "runtime-unavailable",
  "disk-full",
  "unknown",
]);

const BASE_UPDATE_PHASES = new Set([
  "none",
  "waiting-candidate",
  "candidate-requested",
  "candidate-fetching",
  "candidate-ready",
  "staged",
  "activation-ready",
]);

function optionalNonNegativeInteger(value, fallback = 0, maximum = Number.MAX_SAFE_INTEGER) {
  if (value === undefined || value === null) return fallback;
  if (!Number.isSafeInteger(value) || value < 0 || value > maximum) {
    throw new TypeError("Update status numeric fields must be bounded non-negative integers");
  }
  return value;
}

function optionalString(value, fallback) {
  if (value === undefined || value === null || value === "") return fallback;
  if (typeof value !== "string") {
    throw new TypeError("Update status text fields must be strings");
  }
  return value;
}

const ISO_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$/;

function optionalTimestamp(value) {
  if (value === undefined || value === null || value === "") return "";
  if (
    typeof value !== "string"
    || value.length > 64
    || !ISO_TIMESTAMP.test(value)
    || !Number.isFinite(Date.parse(value))
  ) {
    throw new TypeError("Update status manualCheckCompletedAt must be a bounded ISO timestamp");
  }
  return value;
}

function optionalRemoteCheckReason(value) {
  if (value === undefined || value === null || value === "") return "";
  if (typeof value !== "string" || !REMOTE_CHECK_REASONS.has(value)) {
    throw new TypeError("Update status has unsupported remoteCheckReason");
  }
  return value;
}

const BASE_RESOLUTION_RELATIONS = new Set([
  "exact",
  "compatible-ancestor",
  "newer-published",
  "latest-published",
  "waiting",
]);

const BASE_RESOLUTION_REASONS = new Set([
  "exact-commit-published",
  "exact-commit-cached",
  "exact-unpublished-compatible-ancestor",
  "exact-unpublished-newer-published",
  "exact-unpublished-latest-published",
  "no-published-candidate-known",
]);

const SHA40 = /^[0-9a-f]{40}$/;
const BASE_RESOLUTION_MAX_AGE_SECONDS = 315_360_000; // 10 years

function optionalBaseResolution(value) {
  if (value === undefined || value === null) return null;
  if (typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("Update status baseResolution must be a structured snapshot");
  }
  const requestedSourceCommit = value.requestedSourceCommit ?? value.requested_source_commit;
  const sourceCommit = value.sourceCommit ?? value.source_commit ?? null;
  if (typeof requestedSourceCommit !== "string" || !SHA40.test(requestedSourceCommit)) {
    throw new TypeError("Update status baseResolution has invalid requestedSourceCommit");
  }
  if (sourceCommit !== null && (typeof sourceCommit !== "string" || !SHA40.test(sourceCommit))) {
    throw new TypeError("Update status baseResolution has invalid sourceCommit");
  }
  if (typeof value.relation !== "string" || !BASE_RESOLUTION_RELATIONS.has(value.relation)) {
    throw new TypeError("Update status baseResolution has unsupported relation");
  }
  if (typeof value.reason !== "string" || !BASE_RESOLUTION_REASONS.has(value.reason)) {
    throw new TypeError("Update status baseResolution has unsupported reason");
  }
  const ageSeconds = optionalNonNegativeInteger(
    value.ageSeconds ?? value.age_seconds,
    0,
    BASE_RESOLUTION_MAX_AGE_SECONDS,
  );
  if (value.waiting !== undefined && typeof value.waiting !== "boolean") {
    throw new TypeError("Update status baseResolution waiting must be a boolean");
  }
  return Object.freeze({
    requestedSourceCommit,
    sourceCommit,
    relation: value.relation,
    reason: value.reason,
    ageSeconds,
    waiting: value.waiting === true || sourceCommit === null,
  });
}

const HOST_POWER_ACTIONS = new Set(["restart", "shutdown", "unknown", "unavailable"]);
const HOST_POWER_STATUSES = new Set(["pending", "stopping", "syncing", "rebooting", "powering-off", "failed", "unknown", "unavailable"]);
const HOST_POWER_STAGES = new Set(["accepted", "supervisor-quiesce", "host-agents", "filesystem-sync", "root-readonly", "unknown", "unavailable"]);
const HOST_POWER_FAILURES = new Set(["supervisor-quiesce-failed", "host-agents-failed", "sync-failed", "remount-failed", "root-still-writable", "kernel-transition-returned", "unknown", "unavailable"]);
const HOST_REMOUNT_ERRORS = new Set(["device-busy", "invalid-argument", "permission-denied", "not-a-mountpoint", "unsupported-operation", "read-only-filesystem", "missing-target", "unclassified-mount-error", "no-mount-error-output", "unavailable"]);

function optionalHostPower(value) {
  if (value === undefined || value === null) return null;
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("Host power diagnostic must be a structured snapshot");
  }
  const fields = [
    ["lastAction", HOST_POWER_ACTIONS],
    ["lastStatus", HOST_POWER_STATUSES],
    ["lastStage", HOST_POWER_STAGES],
    ["lastFailure", HOST_POWER_FAILURES],
  ];
  const snapshot = {};
  for (const [key, allowed] of fields) {
    if (typeof value[key] !== "string" || !allowed.has(value[key])) {
      throw new TypeError(`Host power diagnostic has unsupported ${key}`);
    }
    snapshot[key] = value[key];
  }
  const mountError = value.lastMountError ?? "unavailable";
  if (typeof mountError !== "string" || !HOST_REMOUNT_ERRORS.has(mountError)) {
    throw new TypeError("Host power diagnostic has unsupported lastMountError");
  }
  snapshot.lastMountError = mountError;
  return Object.freeze(snapshot);
}

export function validateUpdateStatusSnapshot(value) {
  if (!value || typeof value !== "object") {
    throw new TypeError("Update status snapshot must be an object");
  }
  if (typeof value.sourceSha !== "string" || value.sourceSha.length === 0) {
    throw new TypeError("Update status requires sourceSha");
  }
  if (typeof value.status !== "string" || value.status.length === 0) {
    throw new TypeError("Update status requires status");
  }
  if (typeof value.applyMode !== "string" || value.applyMode.length === 0) {
    throw new TypeError("Update status requires applyMode");
  }
  const phase = optionalString(value.phase, "idle");
  if (!UPDATE_PHASES.has(phase)) {
    throw new TypeError(`Unsupported update phase: ${phase}`);
  }
  const updateTransport = optionalString(value.updateTransport, "unavailable");
  if (!UPDATE_TRANSPORTS.has(updateTransport)) {
    throw new TypeError("Update status has unsupported transport");
  }
  const deliveryNumber = optionalNonNegativeInteger(
    value.deliveryNumber ?? value.versionNumber,
    0,
    1_000_000,
  );
  const baseUpdatePhase = optionalString(
    value.baseUpdatePhase,
    value.bootRefreshRequired === true ? "waiting-candidate" : "none",
  );
  if (!BASE_UPDATE_PHASES.has(baseUpdatePhase)) {
    throw new TypeError(`Unsupported Base update phase: ${baseUpdatePhase}`);
  }
  return Object.freeze({
    sourceSha: value.sourceSha,
    deliveryNumber,
    versionNumber: deliveryNumber,
    runtimeSurfaceSha: optionalString(value.runtimeSurfaceSha, value.sourceSha),
    targetSha: optionalString(value.targetSha, ""),
    status: value.status,
    phase,
    applyMode: value.applyMode,
    updateTransport,
    attemptId: optionalString(value.attemptId, ""),
    bootRefreshRequired: value.bootRefreshRequired === true,
    baseUpdatePhase,
    baseUpdateSha: optionalString(value.baseUpdateSha, ""),
    checkedAt: optionalString(value.checkedAt, "unknown"),
    lastAppliedSha: optionalString(value.lastAppliedSha, ""),
    lastAppliedAt: optionalString(value.lastAppliedAt, "unknown"),
    lastApplyDurationSeconds: optionalNonNegativeInteger(value.lastApplyDurationSeconds, 0, 3600),
    lastStageDurationSeconds: optionalNonNegativeInteger(value.lastStageDurationSeconds, 0, 3600),
    rejectedSha: optionalString(value.rejectedSha, ""),
    lastError: optionalString(value.lastError, ""),
    healthToken: optionalString(value.healthToken, ""),
    manualCheckAvailable: value.manualCheckAvailable === true,
    manualCheckPending: value.manualCheckPending === true,
    manualCheckCompletedAt: optionalTimestamp(value.manualCheckCompletedAt),
    remoteCheckReason: optionalRemoteCheckReason(value.remoteCheckReason),
    baseResolution: optionalBaseResolution(value.baseResolution),
    hostPower: optionalHostPower(value.hostPower),
  });
}

export function assertUpdateStatusPort(port) {
  if (!port || typeof port !== "object" || port.schema !== UPDATE_STATUS_SCHEMA) {
    throw new TypeError("A compatible update-status port is required");
  }
  if (typeof port.getSnapshot !== "function" || typeof port.subscribe !== "function") {
    throw new TypeError("Update-status port must implement getSnapshot() and subscribe()");
  }
  const snapshot = port.getSnapshot();
  if (snapshot !== null) validateUpdateStatusSnapshot(snapshot);
  return port;
}
