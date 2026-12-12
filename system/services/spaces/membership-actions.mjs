import {
  SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
  assertSpaceMembershipActionsPort,
  isSpaceMembershipActionSupported,
  validateSpaceMembershipActionRequest,
  validateSpaceMembershipActionResult,
} from "../../contracts/space-membership-actions.mjs";
import {
  assertSpacesPort,
  validateSpacesSnapshot,
} from "../../contracts/spaces.mjs";

function assertVisibleSpace(spaces, spaceId) {
  const snapshot = validateSpacesSnapshot(spaces.getSnapshot());
  if (snapshot.state !== "ready") {
    throw new Error("Space membership actions are unavailable while the Spaces catalog is not ready");
  }
  if (!snapshot.spaces.some((space) => space.id === spaceId)) {
    throw new Error("Space membership target is not available to the current account");
  }
}

function request(action, spaceId, targetUserId, idempotencyKey, role = undefined) {
  const value = {
    schema: SPACE_MEMBERSHIP_ACTION_REQUEST_SCHEMA,
    action,
    spaceId,
    targetUserId,
    idempotencyKey,
  };
  if (action === "change-role") value.role = role;
  return validateSpaceMembershipActionRequest(value);
}

export function createSpaceMembershipActionsRuntime({ spaces, membershipActions } = {}) {
  const spacesPort = assertSpacesPort(spaces);
  const actionsPort = assertSpaceMembershipActionsPort(membershipActions);

  const execute = async (
    action,
    spaceId,
    targetUserId,
    idempotencyKey,
    role = undefined,
  ) => {
    if (!isSpaceMembershipActionSupported(actionsPort.getSnapshot(), action)) {
      throw new Error(`Space membership action is unavailable: ${action}`);
    }

    assertVisibleSpace(spacesPort, spaceId);
    const value = request(action, spaceId, targetUserId, idempotencyKey, role);

    const result = action === "change-role" ? await actionsPort.changeMemberRole(value)
      : action === "suspend" ? await actionsPort.suspendMember(value)
        : action === "reactivate" ? await actionsPort.reactivateMember(value)
          : await actionsPort.removeMember(value);
    // Whatever the port claims, only a result that reaches the requested
    // end state may be presented as a confirmed management action.
    return validateSpaceMembershipActionResult(result, value);
  };

  return Object.freeze({
    changeMemberRole(spaceId, targetUserId, role, idempotencyKey) {
      return execute("change-role", spaceId, targetUserId, idempotencyKey, role);
    },
    suspendMember(spaceId, targetUserId, idempotencyKey) {
      return execute("suspend", spaceId, targetUserId, idempotencyKey);
    },
    reactivateMember(spaceId, targetUserId, idempotencyKey) {
      return execute("reactivate", spaceId, targetUserId, idempotencyKey);
    },
    removeMember(spaceId, targetUserId, idempotencyKey) {
      return execute("remove", spaceId, targetUserId, idempotencyKey);
    },
  });
}
