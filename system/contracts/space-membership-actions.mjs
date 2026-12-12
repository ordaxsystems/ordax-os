export const SPACE_MEMBERSHIP_ACTIONS_SCHEMA = "ordax.space-membership-actions/1";
export const SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA = "ordax.space-membership-action-request/1";
export const SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA = "ordax.space-membership-action-result/1";

const ACTIONS = new Set(["change-role", "suspend", "reactivate", "remove"]);
const ASSIGNABLE_ROLES = new Set(["admin", "member", "viewer"]);
const BASE_FIELDS = new Set([
  "schema",
  "action",
  "spaceId",
  "targetUserId",
  "idempotencyKey",
]);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function objectValue(value, label) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError(`${label} must be an object`);
  }
  return value;
}

function boundedText(value, label, max = 160) {
  if (typeof value !== "string" || value.length > max || value.includes("\0")) {
    throw new TypeError(`${label} must be bounded text`);
  }
  const normalized = value.trim();
  if (!normalized) throw new TypeError(`${label} must be bounded text`);
  return normalized;
}

function idempotencyKey(value) {
  if (typeof value !== "string" || !UUID.test(value)) {
    throw new TypeError("Space membership idempotencyKey must be a UUID");
  }
  return value.toLowerCase();
}

function assertExactFields(raw) {
  const allowed = new Set(BASE_FIELDS);
  if (raw.action === "change-role") allowed.add("role");
  for (const key of Object.keys(raw)) {
    if (!allowed.has(key)) {
      throw new TypeError(`Space membership request contains unsupported field ${key}`);
    }
  }
}

export function validateSpaceMembershipActionsSnapshot(value) {
  const raw = objectValue(value, "Space membership actions snapshot");
  const supportedActions = raw.supportedActions ?? [];
  if (!Array.isArray(supportedActions) || supportedActions.length > ACTIONS.size) {
    throw new TypeError("Space membership supportedActions must be a bounded array");
  }
  const seen = new Set();
  const normalized = supportedActions.map((action) => {
    if (!ACTIONS.has(action) || seen.has(action)) {
      throw new TypeError(`Unsupported or duplicate Space membership action: ${String(action)}`);
    }
    seen.add(action);
    return action;
  });
  return Object.freeze({ supportedActions: Object.freeze(normalized) });
}

export function validateSpaceMembershipActionRequest(value) {
  const raw = objectValue(value, "Space membership action request");
  if (raw.schema !== SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA || !ACTIONS.has(raw.action)) {
    throw new TypeError("Space membership request schema/action is invalid");
  }
  assertExactFields(raw);

  const request = {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action: raw.action,
    spaceId: boundedText(raw.spaceId, "Space membership spaceId"),
    targetUserId: boundedText(raw.targetUserId, "Space membership targetUserId"),
    idempotencyKey: idempotencyKey(raw.idempotencyKey),
  };

  if (raw.action === "change-role") {
    if (!ASSIGNABLE_ROLES.has(raw.role)) {
      throw new TypeError("Space membership role is not assignable through membership actions");
    }
    request.role = raw.role;
  }

  return Object.freeze(request);
}

export function validateSpaceMembershipActionResult(value, requestValue = null) {
  const raw = objectValue(value, "Space membership action result");
  const expected = new Set(["schema", "spaceId", "targetUserId", "role", "state", "removed", "changed"]);
  if (Object.keys(raw).length !== expected.size || Object.keys(raw).some((key) => !expected.has(key))) {
    throw new TypeError("Space membership action result fields are invalid");
  }
  if (raw.schema !== SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA
      || !ASSIGNABLE_ROLES.has(raw.role)
      || !["active", "suspended"].includes(raw.state)
      || typeof raw.removed !== "boolean"
      || typeof raw.changed !== "boolean") {
    throw new TypeError("Space membership action result is invalid");
  }
  const result = Object.freeze({
    schema: SPACE_MEMBERSHIP_ACTION_RESULT_SCHEMA,
    spaceId: boundedText(raw.spaceId, "Space membership result spaceId"),
    targetUserId: boundedText(raw.targetUserId, "Space membership result targetUserId"),
    role: raw.role,
    state: raw.state,
    removed: raw.removed,
    changed: raw.changed,
  });
  if (requestValue !== null) {
    // A result only confirms the action it was asked for: the same Space
    // and member, and the end state that action means. changed=false is
    // an honest idempotent replay when that end state already held.
    const request = validateSpaceMembershipActionRequest(requestValue);
    const endStateReached = result.spaceId === request.spaceId
      && result.targetUserId === request.targetUserId
      && (request.action === "remove"
        ? result.removed
        : !result.removed && (request.action === "suspend"
          ? result.state === "suspended"
          : request.action === "reactivate"
            ? result.state === "active"
            : result.role === request.role));
    if (!endStateReached) {
      throw new TypeError("Space membership action result does not confirm the requested end state");
    }
  }
  return result;
}
export function isSpaceMembershipActionSupported(snapshotValue, action) {
  const snapshot = validateSpaceMembershipActionsSnapshot(snapshotValue);
  return ACTIONS.has(action) && snapshot.supportedActions.includes(action);
}

export function assertSpaceMembershipActionsPort(port) {
  if (!port || typeof port !== "object" || port.schema !== SPACE_MEMBERSHIP_ACTIONS_SCHEMA) {
    throw new TypeError("A compatible Space membership actions port is required");
  }
  for (const method of [
    "getSnapshot",
    "subscribe",
    "refresh",
    "changeMemberRole",
    "suspendMember",
    "reactivateMember",
    "removeMember",
  ]) {
    if (typeof port[method] !== "function") {
      throw new TypeError(`Space membership actions port must implement ${method}()`);
    }
  }
  validateSpaceMembershipActionsSnapshot(port.getSnapshot());
  return port;
}

export const SPACE_MEMBERSHIP_ACTIONS = Object.freeze([...ACTIONS]);
export const SPACE_MEMBERSHIP_ASSIGNABLE_ROLES = Object.freeze([...ASSIGNABLE_ROLES]);
