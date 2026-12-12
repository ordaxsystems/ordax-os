// Bounded wait for account identity actions.
//
// AT4 root cause: sign-in/register/sign-out (and the session refresh after
// them) were awaited without any bound. A stalled network/host promise kept
// the pending flag set forever, so the account footer (Back / Continue
// without account / Sign in) stayed disabled with no way out. Racing the
// action against a deadline lets the UI clear pending, show a retryable
// message and fence the late completion by ordinal; the underlying action
// is not cancelled and a late success still arrives through the session
// subscription.
export const IDENTITY_ACTION_TIMEOUT_MS = 30000;

export class IdentityActionTimeoutError extends Error {
  constructor(timeoutMs) {
    super(`Identity action did not finish within ${timeoutMs}ms`);
    this.name = "IdentityActionTimeoutError";
    this.code = "identity-action-timeout";
    this.timeoutMs = timeoutMs;
  }
}

export function withIdentityActionTimeout(
  promise,
  timeoutMs = IDENTITY_ACTION_TIMEOUT_MS,
  timers = globalThis,
) {
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new TypeError("Identity action timeout must be a positive number");
  }
  let timer = null;
  const deadline = new Promise((_, reject) => {
    timer = timers.setTimeout(
      () => reject(new IdentityActionTimeoutError(timeoutMs)),
      timeoutMs,
    );
    // Never keep a host process alive just for this UI deadline.
    timer?.unref?.();
  });
  return Promise.race([Promise.resolve(promise), deadline]).finally(() => {
    if (timer !== null) timers.clearTimeout(timer);
  });
}
