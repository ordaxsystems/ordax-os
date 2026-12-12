/** DEPRECATED compatibility facade: not in the owner/local action path (direct executor with log). Kept because tests/legacy Studio imports still reference it; it must not bar owner actions. */
import { createDeviceActionPreflight } from "./action-preflight.mjs";

export const STUDIO_DEVICE_ACTION_AUTHORIZATION_SCHEMA =
  "ordax.studio-device-action-authorization/1";

export function createStudioDeviceActionAuthorizer(options = {}) {
  const preflight = createDeviceActionPreflight(options);
  return Object.freeze({
    schema: STUDIO_DEVICE_ACTION_AUTHORIZATION_SCHEMA,
    async authorize(request, grant) {
      const inspected = await preflight.check(request, grant);
      return Object.freeze({
        ...inspected,
        schema: STUDIO_DEVICE_ACTION_AUTHORIZATION_SCHEMA,
      });
    },
  });
}
