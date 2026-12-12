// One presentation deadline for awaited workspace actions and reads.
// The host operation is never cancelled and a timeout never claims the
// host did not apply anything; it only returns the controls to the user
// with the owner's existing named failure. A late settle is ignored and
// can never repaint over the failure or raise an unhandled rejection.
export const WORKSPACE_ACTION_TIMEOUT_MS = 30_000;

/**
 * Generic so lazy() component props survive the deadline wrapper in TSX
 * consumers; without it the untyped .mjs erases them to {}.
 * @template T
 * @param {() => Promise<T> | T} operation
 * @param {number} [timeoutMs]
 * @returns {Promise<T>}
 */
export async function runWorkspaceActionWithDeadline(operation, timeoutMs = WORKSPACE_ACTION_TIMEOUT_MS) {
  if (typeof operation !== 'function') throw new TypeError('Workspace action deadline requires an operation');
  let timer = null;
  try {
    return await Promise.race([
      Promise.resolve().then(operation),
      new Promise((_, reject) => {
        timer = setTimeout(() => {
          const error = new Error('Workspace action deadline exceeded');
          error.name = 'TimeoutError';
          reject(error);
        }, timeoutMs);
      }),
    ]);
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}
