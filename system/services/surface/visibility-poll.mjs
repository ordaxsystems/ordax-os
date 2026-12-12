// A poll that only runs while its document is visible.
//
// Hidden documents must not keep reading host ports or re-rendering clocks:
// the interval is cleared on hide, and returning to visible runs the task
// exactly once before the interval restarts, so state is fresh without a
// burst of missed ticks. A missing document (tests, non-DOM hosts) counts
// as visible, preserving the previous always-on behaviour there.
export function createVisibilityPoll({
  documentObject = globalThis.document,
  intervalMs,
  // Optional dynamic delay: when given, each wake-up is a one-shot timeout
  // scheduled nextDelayMs() from now (e.g. aligned to the next minute
  // boundary for a HH:MM clock) instead of a free-running interval.
  nextDelayMs = null,
  task,
  setIntervalFn = globalThis.setInterval,
  clearIntervalFn = globalThis.clearInterval,
  setTimeoutFn = globalThis.setTimeout,
  clearTimeoutFn = globalThis.clearTimeout,
} = {}) {
  if (typeof task !== "function") {
    throw new TypeError("Visibility poll requires a task function");
  }
  if (nextDelayMs !== null && typeof nextDelayMs !== "function") {
    throw new TypeError("Visibility poll nextDelayMs must be a function");
  }
  let timer = null;
  let destroyed = false;

  const isVisible = () =>
    !documentObject || documentObject.visibilityState !== "hidden";

  const stopTimer = () => {
    if (timer !== null) {
      if (nextDelayMs !== null) clearTimeoutFn(timer);
      else clearIntervalFn(timer);
      timer = null;
    }
  };

  const startTimer = () => {
    if (destroyed || timer !== null || !isVisible()) return;
    if (nextDelayMs !== null) {
      timer = setTimeoutFn(() => {
        timer = null;
        if (destroyed || !isVisible()) return;
        // A throwing task (e.g. a tray render hitting bad host data) must
        // not kill the poll forever: reschedule first-class, then let the
        // error surface instead of swallowing it.
        try { task(); } finally { startTimer(); }
      }, nextDelayMs());
      return;
    }
    timer = setIntervalFn(() => {
      // A tick that lands after hiding (throttled timers can race the
      // event) must not run the task against a hidden document.
      if (isVisible()) task();
    }, intervalMs);
  };

  const onVisibilityChange = () => {
    if (destroyed) return;
    if (isVisible()) {
      try { task(); } finally { startTimer(); }
    } else {
      stopTimer();
    }
  };

  documentObject?.addEventListener?.("visibilitychange", onVisibilityChange, {
    passive: true,
  });
  if (isVisible()) {
    try { task(); } finally { startTimer(); }
  }

  return Object.freeze({
    destroy() {
      destroyed = true;
      stopTimer();
      documentObject?.removeEventListener?.(
        "visibilitychange",
        onVisibilityChange,
      );
    },
  });
}
