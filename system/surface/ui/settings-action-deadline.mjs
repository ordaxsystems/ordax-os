// Presentation-only deadline for Settings host actions and reads (connector
// status/configure, keyboard-layout read/configure, network status,
// management status and actions, local-session configure/remove/lock, and
// the audio/display device controls mounted by Settings). The host owns each
// operation and may still complete it after the deadline; a hung action must
// never trap Settings in a pending state with disabled controls, no named
// failure and no retry. A late settle is ignored by the caller through its
// action ordinal where one exists, and a late rejection never surfaces as an
// unhandled rejection.
export const SETTINGS_ACTION_TIMEOUT_MS = 30_000;

export async function runSettingsActionWithDeadline(
  operation,
  timeoutMs = SETTINGS_ACTION_TIMEOUT_MS,
) {
  if (typeof operation !== "function") {
    throw new TypeError("Settings action deadline requires an operation");
  }
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs <= 0) {
    throw new RangeError("Settings action deadline must be a positive integer");
  }
  let timer;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(() => {
      const error = new Error("Settings action deadline exceeded");
      error.code = "settings-action-deadline";
      reject(error);
    }, timeoutMs);
  });
  try {
    return await Promise.race([Promise.resolve().then(operation), expired]);
  } finally {
    clearTimeout(timer);
  }
}
