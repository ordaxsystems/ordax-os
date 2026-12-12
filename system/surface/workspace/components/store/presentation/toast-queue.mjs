// One toast at a time, in arrival order. A second message never overwrites
// the one on screen: it waits its turn, duplicates coalesce, and the queue
// is bounded so a burst cannot stack without limit.
export const MAX_QUEUED_TOASTS = 3;

export function toastDurationMs(message, tone = "information") {
  const reading = 4200 + Math.max(0, String(message).length - 60) * 40;
  const floor = tone === "attention" ? 7000 : 4200;
  return Math.min(10000, Math.max(floor, reading));
}

export function createToastQueue({
  show,
  hide,
  setTimer = (callback, ms) => setTimeout(callback, ms),
  clearTimer = (timer) => clearTimeout(timer),
  now = () => Date.now(),
} = {}) {
  if (typeof show !== "function" || typeof hide !== "function") {
    throw new TypeError("Toast queue requires show and hide callbacks");
  }
  const queue = [];
  let current = null;
  let timer = null;
  let deadline = 0;
  let remaining = 0;
  let paused = false;
  let destroyed = false;

  const arm = (ms) => {
    remaining = ms;
    deadline = now() + ms;
    timer = setTimer(expire, ms);
  };
  const disarm = () => {
    if (timer !== null) clearTimer(timer);
    timer = null;
  };
  function expire() {
    timer = null;
    current = null;
    paused = false;
    if (queue.length === 0) { hide(); return; }
    present(queue.shift());
  }
  function present(entry) {
    current = entry;
    paused = false;
    show(entry);
    arm(toastDurationMs(entry.message, entry.tone));
  }

  return Object.freeze({
    notify(message, tone = "information") {
      if (destroyed) return false;
      const text = String(message ?? "");
      if (!text) return false;
      const entry = { message: text, tone: tone === "attention" ? "attention" : "information" };
      if (current?.message === text && current.tone === entry.tone) return false;
      if (queue.some((queued) => queued.message === text && queued.tone === entry.tone)) return false;
      if (!current) { present(entry); return true; }
      if (queue.length >= MAX_QUEUED_TOASTS) {
        // Attention displaces the oldest queued information; a full queue of
        // attention drops the newcomer instead of growing without limit.
        const displace = entry.tone === "attention"
          ? queue.findIndex((queued) => queued.tone !== "attention")
          : -1;
        if (displace === -1) return false;
        queue.splice(displace, 1);
      }
      queue.push(entry);
      return true;
    },
    pause() {
      if (!current || paused) return;
      paused = true;
      remaining = Math.max(0, deadline - now());
      disarm();
    },
    resume() {
      if (!current || !paused || destroyed) return;
      paused = false;
      arm(remaining);
    },
    dismiss() {
      if (!current) return;
      disarm();
      expire();
    },
    destroy() {
      destroyed = true;
      disarm();
      queue.length = 0;
      current = null;
      paused = false;
      hide();
    },
    get pendingCount() { return queue.length; },
    get currentMessage() { return current?.message ?? null; },
  });
}
