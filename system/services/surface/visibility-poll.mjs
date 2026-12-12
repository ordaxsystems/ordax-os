// A poll that only runs while its document is visible.
//
// Hidden documents must not keep reading host ports or re-rendering clocks:
// the interval is cleared on hide, and returning to visible runs the task
// exactly once before the interval restarts, so state is fresh without a
// burst of missed ticks. A missing document (tests, non-DOM hosts) counts
// as visible, preserving the previous always-on behaviour there.
//
// Visibility is not the only return signal. A system suspend/resume (lid
// close on the notebook) or a back/forward-cache restore can leave
// visibilityState at "visible" the whole time while the page's timers
// were frozen: the pending wake-up then fires late, or at an arbitrary
// offset, and a clock keeps showing the pre-suspend time. The document
// "resume" event (frozen page resumed) and a persisted window "pageshow"
// (bfcache restore) therefore count as returns too: the pending timer is
// dropped, the task runs exactly once, and the next wake-up is scheduled
// fresh from the current time — for the tray clock, realigned to the
// next minute boundary instead of wherever the frozen timer landed.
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

  // Suspend/resume and bfcache returns do not toggle visibility, so the
  // visibility path above never runs for them. Unlike a visibility return
  // (whose pending timer is still trustworthy), a frozen page's pending
  // wake-up is not: drop it and reschedule from the current time.
  const onReturnSignal = () => {
    if (destroyed || !isVisible()) return;
    stopTimer();
    try { task(); } finally { startTimer(); }
  };
  const onPageShow = (event) => {
    // A non-persisted pageshow is an ordinary navigation, not a return
    // from a frozen/discarded state; the initial run already covered it.
    if (event?.persisted === true) onReturnSignal();
  };
  const windowObject = documentObject?.defaultView ?? null;

  documentObject?.addEventListener?.("visibilitychange", onVisibilityChange, {
    passive: true,
  });
  documentObject?.addEventListener?.("resume", onReturnSignal, {
    passive: true,
  });
  windowObject?.addEventListener?.("pageshow", onPageShow, {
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
      documentObject?.removeEventListener?.("resume", onReturnSignal);
      windowObject?.removeEventListener?.("pageshow", onPageShow);
    },
  });
}
