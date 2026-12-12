import { validatePowerStatusSnapshot } from "../../contracts/power-status.mjs";

// Presentation-only deadline for tray battery reads. The host owns the
// power-status port; a stalled provider may continue its own operation, but
// must not hide the tray item, freeze the quick panel as "current", or block
// subsequent polls and reopen retries.
export const POWER_STATUS_READ_TIMEOUT_MS = 5_000;

export function assertPowerStatusReadTimeout(timeoutMs) {
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs <= 0) {
    throw new RangeError("Power status read deadline must be a positive integer");
  }
  return timeoutMs;
}

export async function readPowerStatusWithDeadline(
  port,
  timeoutMs = POWER_STATUS_READ_TIMEOUT_MS,
) {
  assertPowerStatusReadTimeout(timeoutMs);
  let timer;
  let settled = false;
  const expired = new Promise((_, reject) => {
    timer = setTimeout(
      () => reject(new Error("Power status read deadline exceeded")),
      timeoutMs,
    );
  });
  const reading = Promise.resolve()
    .then(() => port.read())
    .then((value) => settled ? undefined : validatePowerStatusSnapshot(value));
  try {
    return await Promise.race([reading, expired]);
  } finally {
    settled = true;
    clearTimeout(timer);
  }
}
