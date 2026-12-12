import {
  assertMemoryPort,
  validateMemoryForgetRequest,
  validateMemoryItem,
  validateMemoryOwner,
} from "../../contracts/memory.mjs";
import { assertSyncStateStorePort } from "../../contracts/sync-state-store.mjs";
import { assertSyncTransportPort } from "../../contracts/sync-transport.mjs";

export const MEMORY_SYNC_RUNTIME_SCHEMA = "ordax.memory-sync-runtime/1";
export const MEMORY_SYNC_DATA_CLASS = "memory";
export const MEMORY_SYNC_OBJECT_SCHEMA = "ordax.sync-object/1";
export const MEMORY_SYNC_MUTATION_SCHEMA = "ordax.sync-mutation/1";
export const MEMORY_SYNC_PAYLOAD_SCHEMA = "ordax.memory-sync-payload/1";
export const MEMORY_SYNC_STATE_SCHEMA = "ordax.memory-sync-state/1";
export const MEMORY_SYNC_OBJECT_SCHEMA_VERSION = 1;
export const MEMORY_SYNC_RESOLVER_VERSION = 1;

const MAX_SYNC_OBJECT_ID_CHARS = 160;
const MAX_REMOTE_BATCH = 500;
const MAX_COORDINATION_ENTRIES = 500;
const MAX_FINGERPRINT_CHARS = 65536;
const IDEMPOTENCY_KEY_RE = /^[A-Za-z0-9._:-]{8,128}$/;
const PORTABLE_SCOPES = new Set(["account", "space"]);
const PORTABLE_SENSITIVITY = new Set(["normal", "private"]);
const CONFLICT_REASONS = new Set([
  "same-revision-divergence",
  "concurrent-remote-update",
  "server-conflict",
  "local-change-during-flight",
  "reconciliation-required",
]);
const FORBIDDEN_MEMORY_OBJECT_DOMAIN_FIELDS = new Set([
  "ownerKind",
  "ownerId",
  "scope",
  "spaceId",
  "projectId",
  "kind",
  "sensitivity",
  "content",
  "provenance",
  "sourceTimestamp",
  "retention",
  "retentionPolicy",
  "expiresAt",
  "expiry",
  "expiration",
  "trainingAuthorization",
  "telemetryAuthorization",
  "communityDataAuthorization",
  "grantsToolAuthority",
  "toolAuthority",
  "actionAuthority",
  "modelEgressPermission",
  "entitlement",
  "entitlements",
]);

const NEVER_SYNC_TEXT_PATTERNS = Object.freeze([
  /-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----/i,
  /\bauthorization\s*:\s*bearer\s+[^\s]+/i,
  /\bbearer\s+[A-Za-z0-9._~+/=-]{8,}\b/i,
  /\b(?:access|refresh)[_-]?token\s*[:=]\s*["']?[^\s"']{8,}/i,
  /\bpassword\s*[:=]\s*["']?[^\s"']{8,}/i,
]);

function boundedSubjectId(value) {
  const owner = validateMemoryOwner({ ownerKind: "account", ownerId: value }, "Memory sync subject");
  return owner.ownerId;
}

function requireRevision(value, label = "Memory sync server revision", { allowZero = true } = {}) {
  if (!Number.isSafeInteger(value) || value < (allowZero ? 0 : 1)) {
    throw new TypeError(`${label} must be a ${allowZero ? "non-negative" : "positive"} safe integer`);
  }
  return value;
}

function requireIdempotencyKey(value) {
  if (typeof value !== "string" || !IDEMPOTENCY_KEY_RE.test(value)) {
    throw new TypeError("Memory sync idempotency key must be 8-128 safe characters");
  }
  return value;
}

function exactKeys(value, keys) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  return Object.keys(value).sort().join(",") === [...keys].sort().join(",");
}

function rejectProviderMemoryDomainFields(value) {
  for (const field of FORBIDDEN_MEMORY_OBJECT_DOMAIN_FIELDS) {
    if (Object.prototype.hasOwnProperty.call(value, field)) {
      throw new TypeError("Memory sync object domain authority fields are incompatible");
    }
  }
}

function validateMemorySyncObjectId(value) {
  if (typeof value !== "string" || value.includes("\0")) {
    throw new TypeError("Memory sync object id is invalid");
  }
  const normalized = value.trim();
  if (!normalized || normalized !== value || normalized.length > MAX_SYNC_OBJECT_ID_CHARS) {
    throw new TypeError("Memory sync object id is invalid");
  }
  return normalized;
}

function objectIdForMemoryId(id) {
  try {
    return validateMemorySyncObjectId(id);
  } catch {
    return null;
  }
}

function containsNeverSyncText(item) {
  return NEVER_SYNC_TEXT_PATTERNS.some(
    (pattern) => pattern.test(item.content) || pattern.test(item.provenance),
  );
}

function canonicalMemoryPayload(item) {
  return Object.freeze({
    schema: MEMORY_SYNC_PAYLOAD_SCHEMA,
    memory: item,
  });
}

function canonicalTombstonePayload(request) {
  return Object.freeze({
    schema: MEMORY_SYNC_PAYLOAD_SCHEMA,
    memoryIdentity: Object.freeze({
      id: request.id,
      ownerKind: "account",
      ownerId: request.ownerId,
    }),
  });
}

function mutationFingerprint(mutation) {
  return JSON.stringify({
    objectSchemaVersion: mutation.objectSchemaVersion,
    resolverVersion: mutation.resolverVersion,
    tombstone: mutation.operation === "delete",
    payload: mutation.payload,
  });
}

function objectFingerprint(object) {
  return JSON.stringify({
    objectSchemaVersion: object.objectSchemaVersion,
    resolverVersion: object.resolverVersion,
    tombstone: object.tombstone,
    payload: object.payload,
  });
}

export function classifyMemoryForAccountSync(value, { subjectId } = {}) {
  const subject = boundedSubjectId(subjectId);
  const item = validateMemoryItem(value);
  if (item.ownerKind !== "account") {
    return Object.freeze({ eligible: false, reason: "device-owned", item, objectId: null });
  }
  if (item.ownerId !== subject) {
    return Object.freeze({ eligible: false, reason: "owner-mismatch", item, objectId: null });
  }
  if (!PORTABLE_SCOPES.has(item.scope)) {
    return Object.freeze({ eligible: false, reason: `${item.scope}-scope-local-only`, item, objectId: null });
  }
  if (!PORTABLE_SENSITIVITY.has(item.sensitivity)) {
    return Object.freeze({ eligible: false, reason: "restricted-not-syncable", item, objectId: null });
  }
  if (containsNeverSyncText(item)) {
    return Object.freeze({ eligible: false, reason: "never-sync-secret-material", item, objectId: null });
  }
  const objectId = objectIdForMemoryId(item.id);
  if (objectId === null) {
    return Object.freeze({ eligible: false, reason: "memory-id-not-portable-v1", item, objectId: null });
  }
  return Object.freeze({ eligible: true, reason: "eligible", item, objectId });
}

export function createMemorySyncObject({ item, serverRevision }) {
  const normalized = validateMemoryItem(item);
  const classification = classifyMemoryForAccountSync(normalized, { subjectId: normalized.ownerId });
  if (!classification.eligible) {
    throw new TypeError(`Memory item is not syncable: ${classification.reason}`);
  }
  return Object.freeze({
    $schema: MEMORY_SYNC_OBJECT_SCHEMA,
    objectId: classification.objectId,
    dataClass: MEMORY_SYNC_DATA_CLASS,
    objectSchemaVersion: MEMORY_SYNC_OBJECT_SCHEMA_VERSION,
    resolverVersion: MEMORY_SYNC_RESOLVER_VERSION,
    serverRevision: requireRevision(serverRevision, "Memory sync server revision", { allowZero: false }),
    tombstone: false,
    payload: canonicalMemoryPayload(classification.item),
  });
}

export function createMemorySyncTombstone({ id, ownerId, serverRevision }) {
  const request = validateMemoryForgetRequest({ id, ownerKind: "account", ownerId });
  const objectId = objectIdForMemoryId(request.id);
  if (objectId === null) {
    throw new TypeError("Memory id is not portable in memory sync schema v1");
  }
  return Object.freeze({
    $schema: MEMORY_SYNC_OBJECT_SCHEMA,
    objectId,
    dataClass: MEMORY_SYNC_DATA_CLASS,
    objectSchemaVersion: MEMORY_SYNC_OBJECT_SCHEMA_VERSION,
    resolverVersion: MEMORY_SYNC_RESOLVER_VERSION,
    serverRevision: requireRevision(serverRevision, "Memory sync server revision", { allowZero: false }),
    tombstone: true,
    payload: canonicalTombstonePayload(request),
  });
}

export function validateMemorySyncObject(value, { subjectId } = {}) {
  const subject = boundedSubjectId(subjectId);
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError("Memory sync object must be an object");
  }
  rejectProviderMemoryDomainFields(value);
  if (value.$schema != null && value.$schema !== MEMORY_SYNC_OBJECT_SCHEMA) {
    throw new TypeError("Memory sync object envelope schema is incompatible");
  }
  if (value.dataClass !== MEMORY_SYNC_DATA_CLASS) {
    throw new TypeError("Sync object is not Memory data");
  }
  if (
    value.objectSchemaVersion !== MEMORY_SYNC_OBJECT_SCHEMA_VERSION
    || value.resolverVersion !== MEMORY_SYNC_RESOLVER_VERSION
  ) {
    throw new TypeError("Memory sync object schema/resolver version is incompatible");
  }
  const serverRevision = requireRevision(value.serverRevision, "Memory sync server revision", { allowZero: false });
  if (value.tombstone === true) {
    if (!exactKeys(value.payload, ["schema", "memoryIdentity"])) {
      throw new TypeError("Memory sync tombstone payload fields are incompatible");
    }
    if (value.payload.schema !== MEMORY_SYNC_PAYLOAD_SCHEMA) {
      throw new TypeError("Memory sync tombstone payload schema is incompatible");
    }
    if (!exactKeys(value.payload.memoryIdentity, ["id", "ownerKind", "ownerId"])) {
      throw new TypeError("Memory sync tombstone identity is incompatible");
    }
    const request = validateMemoryForgetRequest(value.payload.memoryIdentity);
    if (request.ownerKind !== "account" || request.ownerId !== subject) {
      throw new Error("Memory sync tombstone owner does not match the active account subject");
    }
    const expectedObjectId = objectIdForMemoryId(request.id);
    if (expectedObjectId === null || value.objectId !== expectedObjectId) {
      throw new Error("Memory sync tombstone stable object identity is invalid");
    }
    return createMemorySyncTombstone({
      id: request.id,
      ownerId: request.ownerId,
      serverRevision,
    });
  }
  if (value.tombstone !== false) {
    throw new TypeError("Memory sync object must declare an explicit tombstone state");
  }
  if (!exactKeys(value.payload, ["schema", "memory"])) {
    throw new TypeError("Memory sync payload fields are incompatible");
  }
  if (value.payload.schema !== MEMORY_SYNC_PAYLOAD_SCHEMA) {
    throw new TypeError("Memory sync payload schema is incompatible");
  }
  const classification = classifyMemoryForAccountSync(value.payload.memory, { subjectId: subject });
  if (!classification.eligible) {
    throw new Error(`Remote Memory object is not eligible for account sync: ${classification.reason}`);
  }
  if (value.objectId !== classification.objectId) {
    throw new Error("Memory sync stable object identity does not match Memory identity");
  }
  return createMemorySyncObject({ item: classification.item, serverRevision });
}

function createUpsertMutation(classification, baseServerRevision, idempotencyKey) {
  return Object.freeze({
    $schema: MEMORY_SYNC_MUTATION_SCHEMA,
    operation: "upsert",
    objectId: classification.objectId,
    dataClass: MEMORY_SYNC_DATA_CLASS,
    objectSchemaVersion: MEMORY_SYNC_OBJECT_SCHEMA_VERSION,
    resolverVersion: MEMORY_SYNC_RESOLVER_VERSION,
    baseServerRevision: requireRevision(baseServerRevision, "Memory sync base server revision"),
    idempotencyKey: requireIdempotencyKey(idempotencyKey),
    payload: canonicalMemoryPayload(classification.item),
  });
}

function createDeleteMutation(request, baseServerRevision, idempotencyKey) {
  const objectId = objectIdForMemoryId(request.id);
  if (objectId === null) return null;
  return Object.freeze({
    $schema: MEMORY_SYNC_MUTATION_SCHEMA,
    operation: "delete",
    objectId,
    dataClass: MEMORY_SYNC_DATA_CLASS,
    objectSchemaVersion: MEMORY_SYNC_OBJECT_SCHEMA_VERSION,
    resolverVersion: MEMORY_SYNC_RESOLVER_VERSION,
    baseServerRevision: requireRevision(baseServerRevision, "Memory sync base server revision"),
    idempotencyKey: requireIdempotencyKey(idempotencyKey),
    payload: canonicalTombstonePayload(request),
  });
}

export function validateMemorySyncMutation(value, { subjectId } = {}) {
  const subject = boundedSubjectId(subjectId);
  if (!exactKeys(value, [
    "$schema",
    "operation",
    "objectId",
    "dataClass",
    "objectSchemaVersion",
    "resolverVersion",
    "baseServerRevision",
    "idempotencyKey",
    "payload",
  ])) {
    throw new TypeError("Memory sync mutation fields are incompatible");
  }
  if (value.$schema !== MEMORY_SYNC_MUTATION_SCHEMA || value.dataClass !== MEMORY_SYNC_DATA_CLASS) {
    throw new TypeError("Memory sync mutation schema/data class is incompatible");
  }
  if (
    value.objectSchemaVersion !== MEMORY_SYNC_OBJECT_SCHEMA_VERSION
    || value.resolverVersion !== MEMORY_SYNC_RESOLVER_VERSION
  ) {
    throw new TypeError("Memory sync mutation version is incompatible");
  }
  const baseServerRevision = requireRevision(value.baseServerRevision, "Memory sync base server revision");
  const idempotencyKey = requireIdempotencyKey(value.idempotencyKey);

  if (value.operation === "upsert") {
    if (!exactKeys(value.payload, ["schema", "memory"]) || value.payload.schema !== MEMORY_SYNC_PAYLOAD_SCHEMA) {
      throw new TypeError("Memory sync upsert payload is incompatible");
    }
    const classification = classifyMemoryForAccountSync(value.payload.memory, { subjectId: subject });
    if (!classification.eligible || value.objectId !== classification.objectId) {
      throw new Error("Memory sync upsert identity is not eligible for the active account");
    }
    return createUpsertMutation(classification, baseServerRevision, idempotencyKey);
  }

  if (value.operation === "delete") {
    if (
      !exactKeys(value.payload, ["schema", "memoryIdentity"])
      || value.payload.schema !== MEMORY_SYNC_PAYLOAD_SCHEMA
      || !exactKeys(value.payload.memoryIdentity, ["id", "ownerKind", "ownerId"])
    ) {
      throw new TypeError("Memory sync delete payload is incompatible");
    }
    const request = validateMemoryForgetRequest(value.payload.memoryIdentity);
    if (request.ownerKind !== "account" || request.ownerId !== subject) {
      throw new Error("Memory sync delete owner does not match the active account");
    }
    const mutation = createDeleteMutation(request, baseServerRevision, idempotencyKey);
    if (mutation === null || value.objectId !== mutation.objectId) {
      throw new Error("Memory sync delete stable object identity is invalid");
    }
    return mutation;
  }

  throw new TypeError("Memory sync mutation operation is incompatible");
}

function validatePersistedConflict(value) {
  if (!exactKeys(value, ["objectId", "reason", "serverRevision"])) {
    throw new TypeError("Persisted Memory sync conflict fields are incompatible");
  }
  const objectId = validateMemorySyncObjectId(value.objectId);
  if (!CONFLICT_REASONS.has(value.reason)) {
    throw new TypeError("Persisted Memory sync conflict reason is incompatible");
  }
  return Object.freeze({
    objectId,
    reason: value.reason,
    serverRevision: requireRevision(
      value.serverRevision,
      "Persisted Memory sync conflict revision",
      { allowZero: false },
    ),
  });
}

function emptyRecoveredState({ recoveryBlocked = false, recoveryBlockReason = null } = {}) {
  return {
    revisions: new Map(),
    fingerprints: new Map(),
    pending: new Map(),
    conflicts: new Map(),
    recovered: false,
    recoveryBlocked,
    recoveryBlockReason,
  };
}

function recoverPersistedState(store, subject) {
  if (!store) return emptyRecoveredState();
  let payload;
  try {
    payload = store.load();
  } catch {
    return emptyRecoveredState({ recoveryBlocked: true, recoveryBlockReason: "state-load-failed" });
  }
  if (payload === null) return emptyRecoveredState();

  try {
    const value = JSON.parse(payload);
    // States persisted before fingerprints were durable carry no
    // "fingerprints" key; they still recover (their same-revision
    // redeliveries stay conservative until the next accepted write
    // re-records the fingerprint). Any other key set is incompatible.
    const stateKeys = value && typeof value === "object" && !Array.isArray(value)
      ? Object.keys(value).sort().join(",")
      : "";
    if (
      stateKeys !== ["$schema", "subjectId", "revisions", "pending", "conflicts"].sort().join(",")
      && !exactKeys(value, ["$schema", "subjectId", "revisions", "pending", "conflicts", "fingerprints"])
    ) {
      throw new TypeError("Persisted Memory sync state fields are incompatible");
    }
    if (value.$schema !== MEMORY_SYNC_STATE_SCHEMA) {
      throw new TypeError("Persisted Memory sync state schema is incompatible");
    }
    const persistedSubject = boundedSubjectId(value.subjectId);
    if (persistedSubject !== subject) return emptyRecoveredState();
    if (!Array.isArray(value.revisions) || !Array.isArray(value.pending) || !Array.isArray(value.conflicts)) {
      throw new TypeError("Persisted Memory sync coordination collections are invalid");
    }
    if (
      value.revisions.length > MAX_COORDINATION_ENTRIES
      || value.pending.length > MAX_COORDINATION_ENTRIES
      || value.conflicts.length > MAX_COORDINATION_ENTRIES
      || (value.fingerprints != null && value.fingerprints.length > MAX_COORDINATION_ENTRIES)
    ) {
      throw new TypeError("Persisted Memory sync coordination state is too large");
    }

    const revisions = new Map();
    for (const entry of value.revisions) {
      if (!exactKeys(entry, ["objectId", "serverRevision"])) {
        throw new TypeError("Persisted Memory sync revision fields are incompatible");
      }
      const objectId = validateMemorySyncObjectId(entry.objectId);
      if (revisions.has(objectId)) throw new TypeError("Duplicate persisted Memory sync revision");
      revisions.set(objectId, requireRevision(entry.serverRevision, "Persisted Memory sync revision"));
    }

    // Fingerprints are part of the durable coordination state: without them
    // a restart cannot tell an idempotent same-revision redelivery from a
    // genuine divergence, and every already-synced object re-fetched after
    // boot would be quarantined as a spurious conflict.
    const fingerprints = new Map();
    if (value.fingerprints != null) {
      if (!Array.isArray(value.fingerprints)) {
        throw new TypeError("Persisted Memory sync fingerprints are invalid");
      }
      for (const entry of value.fingerprints) {
        if (!exactKeys(entry, ["objectId", "fingerprint"])) {
          throw new TypeError("Persisted Memory sync fingerprint fields are incompatible");
        }
        const objectId = validateMemorySyncObjectId(entry.objectId);
        if (fingerprints.has(objectId)) throw new TypeError("Duplicate persisted Memory sync fingerprint");
        if (!revisions.has(objectId)) {
          throw new TypeError("Persisted Memory sync fingerprint has no known revision");
        }
        if (
          typeof entry.fingerprint !== "string"
          || !entry.fingerprint
          || entry.fingerprint.length > MAX_FINGERPRINT_CHARS
        ) {
          throw new TypeError("Persisted Memory sync fingerprint is invalid");
        }
        fingerprints.set(objectId, entry.fingerprint);
      }
    }

    const pending = new Map();
    for (const rawMutation of value.pending) {
      const mutation = validateMemorySyncMutation(rawMutation, { subjectId: subject });
      if (pending.has(mutation.objectId)) throw new TypeError("Duplicate persisted Memory sync mutation");
      const knownRevision = revisions.get(mutation.objectId) ?? 0;
      if (mutation.baseServerRevision > knownRevision) {
        throw new TypeError("Persisted Memory sync mutation is ahead of its known revision");
      }
      pending.set(mutation.objectId, mutation);
    }

    const conflicts = new Map();
    for (const rawConflict of value.conflicts) {
      const conflict = validatePersistedConflict(rawConflict);
      if (conflicts.has(conflict.objectId)) throw new TypeError("Duplicate persisted Memory sync conflict");
      const knownRevision = revisions.get(conflict.objectId) ?? 0;
      if (knownRevision !== conflict.serverRevision) {
        throw new TypeError("Persisted Memory sync conflict revision is inconsistent");
      }
      conflicts.set(conflict.objectId, conflict);
    }

    return {
      revisions,
      fingerprints,
      pending,
      conflicts,
      recovered: true,
      recoveryBlocked: false,
      recoveryBlockReason: null,
    };
  } catch {
    return emptyRecoveredState({ recoveryBlocked: true, recoveryBlockReason: "invalid-persisted-state" });
  }
}

function serializePersistedState(subject, revisions, fingerprints, pending, conflicts) {
  return JSON.stringify({
    $schema: MEMORY_SYNC_STATE_SCHEMA,
    subjectId: subject,
    revisions: [...revisions.entries()]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([objectId, serverRevision]) => ({ objectId, serverRevision })),
    fingerprints: [...fingerprints.entries()]
      .filter(([objectId]) => revisions.has(objectId))
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([objectId, fingerprint]) => ({ objectId, fingerprint })),
    pending: [...pending.values()].sort((left, right) => left.objectId.localeCompare(right.objectId)),
    conflicts: [...conflicts.values()].sort((left, right) => left.objectId.localeCompare(right.objectId)),
  });
}

export function createAccountMemorySyncRuntime({
  memoryPort,
  subjectId,
  authorizeSync,
  createIdempotencyKey,
  syncStateStore = null,
} = {}) {
  const memory = assertMemoryPort(memoryPort);
  const subject = boundedSubjectId(subjectId);
  const stateStore = syncStateStore === null ? null : assertSyncStateStorePort(syncStateStore);
  if (typeof authorizeSync !== "function") {
    throw new TypeError("Memory account sync requires an explicit authorization policy");
  }
  if (typeof createIdempotencyKey !== "function") {
    throw new TypeError("Memory account sync requires createIdempotencyKey()");
  }

  const recovered = recoverPersistedState(stateStore, subject);
  const revisions = recovered.revisions;
  const fingerprints = recovered.fingerprints;
  const pending = recovered.pending;
  const conflicts = recovered.conflicts;
  const recoveryBlocked = recovered.recoveryBlocked;
  let queuePersistence = stateStore?.scope ?? "session";

  const persistCoordinationState = () => {
    if (!stateStore || recoveryBlocked) return false;
    try {
      const saved = stateStore.save(serializePersistedState(subject, revisions, fingerprints, pending, conflicts));
      if (saved === false) queuePersistence = "session";
      else queuePersistence = stateStore.scope;
      return saved;
    } catch {
      queuePersistence = "session";
      return false;
    }
  };

  const isAuthorized = (descriptor) => authorizeSync(Object.freeze({
    subjectId: subject,
    dataClass: MEMORY_SYNC_DATA_CLASS,
    ...descriptor,
  })) === true;

  const recoveryBlockResult = (objectId = null) => Object.freeze({
    status: "blocked",
    reason: "coordination-recovery-required",
    objectId,
  });

  const stageUpsert = (value) => {
    const classification = classifyMemoryForAccountSync(value, { subjectId: subject });
    if (!classification.eligible) {
      return Object.freeze({ status: "local-only", reason: classification.reason, item: classification.item, objectId: null });
    }
    if (recoveryBlocked) return recoveryBlockResult(classification.objectId);
    if (!isAuthorized({ operation: "upsert", item: classification.item })) {
      return Object.freeze({ status: "blocked", reason: "authorization-required", objectId: classification.objectId });
    }
    if (conflicts.has(classification.objectId)) {
      return Object.freeze({ status: "conflict", reason: "manual-resolution-required", objectId: classification.objectId });
    }
    const mutation = createUpsertMutation(
      classification,
      revisions.get(classification.objectId) ?? 0,
      createIdempotencyKey("memory-upsert"),
    );
    pending.set(classification.objectId, mutation);
    persistCoordinationState();
    return Object.freeze({ status: "pending", reason: "queued", objectId: classification.objectId });
  };

  const stageForget = (value) => {
    const request = validateMemoryForgetRequest(value);
    if (request.ownerKind !== "account") {
      return Object.freeze({ status: "local-only", reason: "device-owned", objectId: null });
    }
    if (request.ownerId !== subject) {
      return Object.freeze({ status: "blocked", reason: "owner-mismatch", objectId: null });
    }
    const objectId = objectIdForMemoryId(request.id);
    if (objectId === null) {
      return Object.freeze({ status: "local-only", reason: "memory-id-not-portable-v1", objectId: null });
    }
    if (recoveryBlocked) return recoveryBlockResult(objectId);
    if (!isAuthorized({ operation: "delete", memoryIdentity: request })) {
      return Object.freeze({ status: "blocked", reason: "authorization-required", objectId });
    }
    if (conflicts.has(objectId)) {
      return Object.freeze({ status: "conflict", reason: "manual-resolution-required", objectId });
    }
    const mutation = createDeleteMutation(
      request,
      revisions.get(objectId) ?? 0,
      createIdempotencyKey("memory-delete"),
    );
    if (mutation === null) {
      return Object.freeze({ status: "local-only", reason: "memory-id-not-portable-v1", objectId: null });
    }
    pending.set(objectId, mutation);
    persistCoordinationState();
    return Object.freeze({ status: "pending", reason: "queued", objectId });
  };

  const applyConflictResolution = (resolution) => {
    if (!resolution || typeof resolution !== "object" || Array.isArray(resolution)) {
      throw new TypeError("Memory conflict resolution result must be an object");
    }
    if (resolution.schema !== "ordax.memory-conflict-resolution/1" || resolution.automatic !== false) {
      throw new TypeError("Memory conflict resolution result is incompatible");
    }
    const objectId = validateMemorySyncObjectId(resolution.objectId);
    const conflict = conflicts.get(objectId);
    if (!conflict) throw new Error("Memory conflict is no longer pending");
    const authoritativeRevision = requireRevision(
      resolution.authoritativeServerRevision,
      "Memory conflict authoritative revision",
      { allowZero: false },
    );
    if (authoritativeRevision !== conflict.serverRevision) {
      throw new Error("Memory conflict resolution revision does not match quarantine state");
    }

    if (resolution.decision === "preserve-local-intent") {
      const replacement = validateMemorySyncMutation(resolution.replacementMutation, { subjectId: subject });
      if (
        replacement.objectId !== objectId
        || replacement.baseServerRevision !== authoritativeRevision
        || resolution.discardPendingIntent !== false
        || resolution.requiresRemoteReconciliation !== false
        || resolution.appliesRemoteState !== false
      ) {
        throw new TypeError("Memory preserve-local conflict resolution is incompatible");
      }
      pending.set(objectId, replacement);
      conflicts.delete(objectId);
      revisions.set(objectId, authoritativeRevision);
      persistCoordinationState();
      return Object.freeze({ status: "pending", reason: "local-intent-rebased", objectId });
    }

    if (
      resolution.decision !== "accept-authoritative-remote"
      || resolution.replacementMutation !== null
      || resolution.discardPendingIntent !== true
      || resolution.requiresRemoteReconciliation !== true
      || resolution.appliesRemoteState !== false
    ) {
      throw new TypeError("Memory accept-remote conflict resolution is incompatible");
    }

    pending.delete(objectId);
    revisions.set(objectId, authoritativeRevision);
    conflicts.set(objectId, Object.freeze({
      objectId,
      reason: "reconciliation-required",
      serverRevision: authoritativeRevision,
    }));
    persistCoordinationState();
    return Object.freeze({ status: "reconciliation-required", reason: "authoritative-remote-not-yet-applied", objectId });
  };

  // Remote application is serialized: the revision check, the local
  // remember/forget, the memory flush and the revision/fingerprint record
  // are one atomic unit. Without this, two concurrent pull/restore batches
  // interleave at the flush await — the older revision's content lands last
  // while the newer revision (and its fingerprint) is what gets recorded,
  // so the stale content is silently kept and every re-delivery of the
  // newer object is dismissed as idempotent.
  let remoteApplicationChain = Promise.resolve();
  const enqueueRemoteApplication = (task) => {
    const run = remoteApplicationChain.then(task);
    remoteApplicationChain = run.catch(() => {});
    return run;
  };

  const applyRemoteObjectNow = async (value) => {
    if (!value || typeof value !== "object" || value.dataClass !== MEMORY_SYNC_DATA_CLASS) {
      return Object.freeze({ status: "ignored", reason: "other-data-class", objectId: null });
    }
    if (recoveryBlocked) return recoveryBlockResult(value.objectId ?? null);
    const object = validateMemorySyncObject(value, { subjectId: subject });
    const objectId = object.objectId;
    const operation = object.tombstone ? "restore-delete" : "restore-upsert";
    const descriptor = object.tombstone
      ? { operation, memoryIdentity: object.payload.memoryIdentity }
      : { operation, item: object.payload.memory };
    if (!isAuthorized(descriptor)) {
      return Object.freeze({ status: "blocked", reason: "authorization-required", objectId });
    }

    const knownRevision = revisions.get(objectId) ?? 0;
    const incomingFingerprint = objectFingerprint(object);
    const quarantined = conflicts.get(objectId);
    if (object.serverRevision < knownRevision) {
      return Object.freeze({ status: "ignored", reason: "stale-revision", objectId });
    }
    if (quarantined?.reason === "reconciliation-required") {
      if (object.serverRevision < quarantined.serverRevision) {
        return Object.freeze({ status: "ignored", reason: "stale-reconciliation-revision", objectId });
      }
      if (object.tombstone) {
        memory.forget(object.payload.memoryIdentity);
      } else {
        memory.remember(object.payload.memory);
      }
      await memory.flush();
      pending.delete(objectId);
      conflicts.delete(objectId);
      revisions.set(objectId, object.serverRevision);
      fingerprints.set(objectId, incomingFingerprint);
      persistCoordinationState();
      return Object.freeze({
        status: object.tombstone ? "forgotten" : "applied",
        reason: "authoritative-remote-reconciliation",
        objectId,
      });
    }
    if (object.serverRevision === knownRevision && knownRevision !== 0) {
      if (fingerprints.get(objectId) === incomingFingerprint) {
        return Object.freeze({ status: "ignored", reason: "idempotent", objectId });
      }
      conflicts.set(objectId, Object.freeze({
        objectId,
        reason: "same-revision-divergence",
        serverRevision: object.serverRevision,
      }));
      persistCoordinationState();
      return Object.freeze({ status: "conflict", reason: "same-revision-divergence", objectId });
    }

    if (object.tombstone && pending.get(objectId)?.operation === "delete") {
      // Both sides deleted the same object: the authoritative tombstone at a
      // newer revision fulfils the pending delete intent instead of
      // conflicting with it. Quarantining delete-vs-delete would block
      // account reconciliation on a divergence that does not exist.
      memory.forget(object.payload.memoryIdentity);
      await memory.flush();
      pending.delete(objectId);
      conflicts.delete(objectId);
      revisions.set(objectId, object.serverRevision);
      fingerprints.set(objectId, incomingFingerprint);
      persistCoordinationState();
      return Object.freeze({
        status: "forgotten",
        reason: "convergent-remote-tombstone",
        objectId,
      });
    }

    const pendingMutation = pending.get(objectId);
    if (
      !object.tombstone
      && pendingMutation?.operation === "upsert"
      && mutationFingerprint(pendingMutation) === incomingFingerprint
    ) {
      // Both sides wrote exactly the same content: the authoritative upsert
      // at a newer revision fulfils the pending local upsert (this is also
      // the echo of our own mutation arriving through the pull channel
      // before its acknowledgement). Quarantining identical content as a
      // concurrent-update conflict would block account reconciliation on a
      // divergence that does not exist.
      memory.remember(object.payload.memory);
      await memory.flush();
      pending.delete(objectId);
      conflicts.delete(objectId);
      revisions.set(objectId, object.serverRevision);
      fingerprints.set(objectId, incomingFingerprint);
      persistCoordinationState();
      return Object.freeze({
        status: "applied",
        reason: "convergent-remote-upsert",
        objectId,
      });
    }

    if (pending.has(objectId) || conflicts.has(objectId)) {
      revisions.set(objectId, object.serverRevision);
      conflicts.set(objectId, Object.freeze({
        objectId,
        reason: "concurrent-remote-update",
        serverRevision: object.serverRevision,
      }));
      persistCoordinationState();
      return Object.freeze({ status: "conflict", reason: "concurrent-remote-update", objectId });
    }

    if (object.tombstone) {
      memory.forget(object.payload.memoryIdentity);
    } else {
      memory.remember(object.payload.memory);
    }
    await memory.flush();
    revisions.set(objectId, object.serverRevision);
    fingerprints.set(objectId, incomingFingerprint);
    persistCoordinationState();
    return Object.freeze({
      status: object.tombstone ? "forgotten" : "applied",
      reason: "authoritative-remote-revision",
      objectId,
    });
  };

  const applyRemoteObject = (value) => enqueueRemoteApplication(() => applyRemoteObjectNow(value));

  const applyRemoteBatch = async (values) => {
    if (!Array.isArray(values) || values.length > MAX_REMOTE_BATCH) {
      throw new TypeError("Memory sync remote batch is invalid");
    }
    let applied = 0;
    let ignored = 0;
    let rejected = 0;
    let blocked = 0;
    for (const value of values) {
      if (!value || typeof value !== "object" || value.dataClass !== MEMORY_SYNC_DATA_CLASS) {
        ignored += 1;
        continue;
      }
      try {
        const result = await applyRemoteObject(value);
        if (["applied", "forgotten"].includes(result.status)) applied += 1;
        else if (result.status === "blocked" || result.status === "conflict") blocked += 1;
        else ignored += 1;
      } catch {
        rejected += 1;
      }
    }
    return Object.freeze({ applied, ignored, rejected, blocked, conflictCount: conflicts.size });
  };

  const flush = async (transport) => {
    const remote = assertSyncTransportPort(transport);
    if (recoveryBlocked) {
      return Object.freeze({ ...getSnapshot(), accepted: 0, failures: 0 });
    }
    let accepted = 0;
    let failures = 0;
    for (const [objectId, mutation] of [...pending]) {
      if (conflicts.has(objectId)) continue;
      let ack;
      try {
        ack = await remote.applyMutation(mutation);
      } catch {
        failures += 1;
        continue;
      }
      if (
        !ack
        || typeof ack !== "object"
        || ack.objectId !== objectId
        || ack.dataClass !== MEMORY_SYNC_DATA_CLASS
      ) {
        failures += 1;
        continue;
      }
      // A malformed acknowledgement (missing/invalid server revision) is a
      // per-mutation failure, exactly like a transport error or an ack for
      // the wrong object: letting requireRevision throw here would abort the
      // whole flush, strand every later pending mutation behind this one and
      // reject the account runtime's synchronization pass.
      let serverRevision;
      try {
        serverRevision = requireRevision(
          ack.serverRevision,
          "Memory sync acknowledgement server revision",
          { allowZero: false },
        );
      } catch {
        failures += 1;
        continue;
      }
      // A stale acknowledgement (replayed, or served by a lagging replica)
      // reporting a revision older than the one already known for this
      // object is a per-mutation failure, exactly like a transport error:
      // accepting it would regress the known revision, quarantine the
      // mutation onto a stale conflict base or acknowledge it against a
      // revision the server has not reached, and reopen the door to stale
      // remote objects that applyRemoteObject already refuses. The pending
      // mutation stays untouched for a later retry.
      if (serverRevision < (revisions.get(objectId) ?? 0)) {
        failures += 1;
        continue;
      }
      if (ack.conflict === true) {
        revisions.set(objectId, serverRevision);
        conflicts.set(objectId, Object.freeze({
          objectId,
          reason: "server-conflict",
          serverRevision,
        }));
        persistCoordinationState();
        continue;
      }
      if (ack.conflict !== false) {
        failures += 1;
        continue;
      }
      const current = pending.get(objectId);
      revisions.set(objectId, serverRevision);
      fingerprints.set(objectId, mutationFingerprint(mutation));
      if (current?.idempotencyKey === mutation.idempotencyKey) {
        pending.delete(objectId);
        accepted += 1;
      } else if (current) {
        conflicts.set(objectId, Object.freeze({
          objectId,
          reason: "local-change-during-flight",
          serverRevision,
        }));
      }
      persistCoordinationState();
    }
    return Object.freeze({ ...getSnapshot(), accepted, failures });
  };

  const getSnapshot = () => Object.freeze({
    schema: MEMORY_SYNC_RUNTIME_SCHEMA,
    subjectId: subject,
    pendingMutationCount: pending.size,
    conflictCount: conflicts.size,
    reconciliationRequiredCount: [...conflicts.values()].filter(
      (conflict) => conflict.reason === "reconciliation-required",
    ).length,
    revisionCount: revisions.size,
    queuePersistence,
    recoveredCoordinationState: recovered.recovered,
    recoveryBlocked,
    recoveryBlockReason: recovered.recoveryBlockReason,
    coordinationStateSchema: MEMORY_SYNC_STATE_SCHEMA,
    reconciliationOwnership: "account-runtime",
    ownsCursor: false,
    ownsTransport: false,
    liveClientIntegration: false,
    productionPromoted: false,
  });

  return Object.freeze({
    schema: MEMORY_SYNC_RUNTIME_SCHEMA,
    remember(value) {
      // Stage first: when the upsert is refused by the conflict quarantine
      // or by authorization, the edit must not be applied locally either —
      // applying it anyway would silently drop the sync intent, diverge
      // local state from the staged mutation (which keeps carrying the
      // older content) and let a later reconciliation overwrite an edit
      // the owner believes was saved. A staged ("pending") upsert and a
      // never-syncable ("local-only") object take effect locally as today.
      // A coordination-recovery block is different by design: it freezes
      // synchronization because the coordination state cannot be trusted,
      // but the local Memory store is healthy, so the remember still
      // applies locally and only the sync stays blocked.
      const sync = stageUpsert(value);
      const refused = sync.status === "conflict"
        || (sync.status === "blocked" && sync.reason === "authorization-required");
      const item = refused ? null : memory.remember(value);
      return Object.freeze({ item, sync });
    },
    forget(value) {
      const request = validateMemoryForgetRequest(value);
      // Stage first: when the delete cannot be staged (conflict quarantine,
      // authorization, coordination recovery), the local item must survive —
      // forgetting locally anyway would silently drop the delete intent,
      // diverge local state from the remote object and let a later pull or
      // preserve-local-intent resolution resurrect what the owner forgot.
      // A staged ("pending") delete and a never-syncable ("local-only")
      // object are the two outcomes where the local forget is in effect.
      const sync = stageForget(request);
      const removed = sync.status === "pending" || sync.status === "local-only"
        ? memory.forget(request)
        : false;
      return Object.freeze({ removed, sync });
    },
    stageUpsert,
    stageForget,
    applyConflictResolution,
    applyRemoteObject,
    applyRemoteBatch,
    flush,
    getSnapshot,
    pendingMutations() {
      return Object.freeze([...pending.values()]);
    },
    pendingConflicts() {
      return Object.freeze([...conflicts.values()]);
    },
  });
}
