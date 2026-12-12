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
  task,
  setIntervalFn = globalThis.setInterval,
  clearIntervalFn = globalThis.clearInterval,
} = {}) {
  if (typeof task !== "function") {
    throw new TypeError("Visibility poll requires a task function");
  }
  let timer = null;
  let destroyed = false;

  const isVisible = () =>
    !documentObject || documentObject.visibilityState !== "hidden";

  const stopTimer = () => {
    if (timer !== null) {
      clearIntervalFn(timer);
      timer = null;
    }
  };

  const startTimer = () => {
    if (destroyed || timer !== null || !isVisible()) return;
    timer = setIntervalFn(() => {
      // A tick that lands after hiding (throttled timers can race the
      // event) must not run the task against a hidden document.
      if (isVisible()) task();
    }, intervalMs);
  };

  const onVisibilityChange = () => {
    if (destroyed) return;
    if (isVisible()) {
      task();
      startTimer();
    } else {
      stopTimer();
    }
  };

  documentObject?.addEventListener?.("visibilitychange", onVisibilityChange, {
    passive: true,
  });
  if (isVisible()) {
    task();
    startTimer();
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
