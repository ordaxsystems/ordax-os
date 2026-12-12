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

export const STYLESHEET_LOAD_TIMEOUT_MS = 5_000;

/**
 * Load a stylesheet once per document. Resolves with the link element;
 * rejects with a named error so callers can degrade honestly instead of
 * silently rendering an unstyled screen or blocking boot forever. A
 * request that neither loads nor errors (hung host, dead connection)
 * rejects after the timeout instead of pending forever: the link stays
 * in the document so a late arrival still applies, but the caller
 * proceeds (First Run mounts unstyled rather than never mounting).
 */
export function loadStylesheetOnce(documentObject, href, id, { timeoutMs = STYLESHEET_LOAD_TIMEOUT_MS } = {}) {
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
    let timer = null;
    const settle = (finish, value) => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      finish(value);
    };
    link.addEventListener("load", () => settle(resolve, link), { once: true });
    link.addEventListener("error", () => {
      // A failed load must not poison later attempts (e.g. after update).
      loads.delete(id);
      link.remove?.();
      settle(reject, new Error(`stylesheet-load-failed:${id}`));
    }, { once: true });
    if (Number.isFinite(timeoutMs) && timeoutMs > 0) {
      timer = setTimeout(() => {
        timer = null;
        // Keep the link: if the sheet eventually arrives it still
        // applies. Only the wait is bounded, never the styling.
        loads.delete(id);
        reject(new Error(`stylesheet-load-timeout:${id}`));
      }, timeoutMs);
      timer?.unref?.();
    }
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

export const DEFERRED_STYLESHEET_SELECTOR = "link[data-ordax-deferred-stylesheet]";

const deferredActivations = new WeakMap();

/**
 * Activate the deferred screen stylesheets declared in index.html as
 * low-priority preloads. Flipping rel in place preserves the exact
 * cascade position each sheet had as a blocking stylesheet, so no
 * screen restyles differently; the win is that first paint and the
 * mount gate (ensureStylesheetsLoaded) no longer wait for ~105 KB of
 * CSS belonging to windows that are not open yet. Idempotent per
 * document; resolves with per-sheet outcomes instead of rejecting, so
 * a failed deferred sheet degrades that screen with a named report
 * instead of failing boot.
 */
export function activateDeferredStylesheets(documentObject) {
  if (!documentObject || typeof documentObject.querySelectorAll !== "function") {
    return Promise.resolve(Object.freeze({
      loaded: Object.freeze([]),
      failed: Object.freeze(["deferred-stylesheets-unavailable"]),
    }));
  }
  const existing = deferredActivations.get(documentObject);
  if (existing) return existing;
  const links = [...documentObject.querySelectorAll(DEFERRED_STYLESHEET_SELECTOR)];
  const activation = Promise.all(links.map((link) => new Promise((resolve) => {
    const href = link.href ?? link.getAttribute?.("href") ?? "";
    if (link.sheet && String(link.rel).includes("stylesheet")) {
      resolve({ href, loaded: true });
      return;
    }
    let settled = false;
    const finish = (loaded) => {
      if (settled) return;
      settled = true;
      resolve({ href, loaded });
    };
    link.addEventListener("load", () => finish(true), { once: true });
    link.addEventListener("error", () => finish(false), { once: true });
    link.rel = "stylesheet";
    // A preload that already finished may apply synchronously on the
    // rel flip without firing another load event in some engines.
    if (link.sheet) finish(true);
  }))).then((results) => Object.freeze({
    loaded: Object.freeze(results.filter((r) => r.loaded).map((r) => r.href)),
    failed: Object.freeze(results.filter((r) => !r.loaded).map((r) => r.href)),
  }));
  deferredActivations.set(documentObject, activation);
  return activation;
}
