// Lazy loading for Surface screens that are not part of the first paint.
//
// First paint is the boot screen, the shell/home, the tray and -- when a
// PIN is configured -- the local-session lock. Account, Settings, System,
// Space switcher, Notification center, Store, Terminal and First Run are
// not visible then, so their modules (and the 143 KB first-run stylesheet)
// must not be parsed before the shell can paint. They load through dynamic
// import() after the boot screen is ready, or -- for First Run -- only when
// the durable receipt says onboarding is still pending. The owner image
// seeds a completed receipt, so the common boot never fetches First Run
// code or CSS at all.
//
// Every mount function used here subscribes to Surface renders and renders
// into an already-open window slot on mount, so a screen opened in the
// brief window before its module arrives fills in as soon as it mounts
// instead of staying empty.

export const FIRST_RUN_STYLESHEET_HREF = "../../surface/ui/first-run.css";
export const FIRST_RUN_STYLESHEET_ID = "ordax-first-run-stylesheet";

const stylesheetLoads = new WeakMap();

/**
 * Load a stylesheet once per document. Resolves with the link element;
 * rejects with a named error so callers can degrade honestly instead of
 * silently rendering an unstyled screen or blocking boot forever.
 */
export function loadStylesheetOnce(documentObject, href, id) {
  if (!documentObject?.head || typeof documentObject.createElement !== "function") {
    return Promise.reject(new Error(`stylesheet-unavailable:${id}`));
  }
  let loads = stylesheetLoads.get(documentObject);
  if (!loads) {
    loads = new Map();
    stylesheetLoads.set(documentObject, loads);
  }
  const existing = loads.get(id)
    ?? documentObject.getElementById?.(id)
    ?? null;
  if (existing && typeof existing.then === "function") return existing;
  if (existing) {
    const settled = Promise.resolve(existing);
    loads.set(id, settled);
    return settled;
  }
  const load = new Promise((resolve, reject) => {
    const link = documentObject.createElement("link");
    link.id = id;
    link.rel = "stylesheet";
    link.href = href;
    link.addEventListener("load", () => resolve(link), { once: true });
    link.addEventListener("error", () => {
      // A failed load must not poison later attempts (e.g. after update).
      loads.delete(id);
      link.remove?.();
      reject(new Error(`stylesheet-load-failed:${id}`));
    }, { once: true });
    documentObject.head.append(link);
  });
  loads.set(id, load);
  return load;
}

/**
 * Run `task` after the browser has had a chance to paint, without letting
 * an idle callback starve it: double rAF (first paint committed), then
 * requestIdleCallback with a short timeout cap, or a plain timer where
 * rAF/idle are unavailable (headless, older WebKit). Returns a cancel
 * function. Never throws into the boot path.
 */
export function scheduleAfterFirstPaint(windowObject, task, { idleTimeoutMs = 250 } = {}) {
  let cancelled = false;
  let idleId = null;
  let timerId = null;
  const run = () => {
    if (cancelled) return;
    cancelled = true;
    task();
  };
  const afterPaint = () => {
    if (cancelled) return;
    if (typeof windowObject?.requestIdleCallback === "function") {
      idleId = windowObject.requestIdleCallback(run, { timeout: idleTimeoutMs });
    } else {
      timerId = windowObject.setTimeout(run, 0);
    }
  };
  if (typeof windowObject?.requestAnimationFrame === "function") {
    windowObject.requestAnimationFrame(() => {
      windowObject.requestAnimationFrame(afterPaint);
    });
  } else if (typeof windowObject?.setTimeout === "function") {
    timerId = windowObject.setTimeout(run, 0);
  } else {
    queueMicrotask(run);
  }
  return () => {
    cancelled = true;
    if (idleId !== null && typeof windowObject?.cancelIdleCallback === "function") {
      windowObject.cancelIdleCallback(idleId);
    }
    if (timerId !== null && typeof windowObject?.clearTimeout === "function") {
      windowObject.clearTimeout(timerId);
    }
  };
}
