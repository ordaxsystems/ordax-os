// One owner for publishing committed state to independent callbacks.
// State is already committed before publish in every owner, so a throwing
// listener must neither block later listeners nor make the committed
// operation report failure. Failures are reported, never swallowed, and a
// throwing reporter cannot break the remaining listeners either.
export function notifyCallbackListeners(listeners, reportError, ...args) {
  if (typeof reportError !== "function") {
    throw new TypeError("Callback listener error reporter required");
  }
  for (const listener of [...listeners]) {
    try { listener(...args); }
    catch (error) {
      try { reportError(error); } catch { /* reporter is isolated too */ }
    }
  }
}

// Subscribe with an immediate first call. If that call throws, the caller
// receives the error and no subscription leaks without an unsubscribe
// handle to release it.
export function subscribeWithInitialCall(listeners, listener, ...args) {
  listeners.add(listener);
  try { listener(...args); }
  catch (error) {
    listeners.delete(listener);
    throw error;
  }
  return () => listeners.delete(listener);
}
