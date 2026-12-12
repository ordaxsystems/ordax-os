const BOOT_SCREEN_ID = "ordax-boot-screen";
const ROOT_ID = "ordax-root";
const STATUS_SELECTOR = "[data-ordax-boot-status]";

// Boot accessibility rule: the status line is the single live region.
// Loading stages announce politely as one atomic message; a terminal
// failure escalates that same region to an assertive alert, moves focus
// onto the error cover (never leaving it on a control hidden beneath
// the cover) and makes the covered root inert. Ready hands focus that
// was inside the boot screen to the revealed root instead of dropping
// it when the cover hides, and never steals focus from a surface,
// lock or first-run control that already owns it.
export function createSurfaceBootScreen(documentObject = globalThis.document) {
  if (!documentObject || typeof documentObject.querySelector !== "function") {
    throw new TypeError("Surface boot screen requires a document");
  }
  const element = documentObject.querySelector(`#${BOOT_SCREEN_ID}`);
  if (!(element instanceof Element)) {
    throw new TypeError("Surface boot screen element is missing");
  }
  const status = element.querySelector(STATUS_SELECTOR);
  if (!(status instanceof Element)) {
    throw new TypeError("Surface boot screen status element is missing");
  }

  let finished = false;

  const root = () => {
    const candidate = documentObject.querySelector(`#${ROOT_ID}`);
    return candidate instanceof Element ? candidate : null;
  };
  const focusInsideBoot = () => {
    const active = documentObject.activeElement;
    return Boolean(
      active &&
        typeof element.contains === "function" &&
        element.contains(active),
    );
  };
  const focusElement = (target) => {
    if (!target || typeof target.focus !== "function") return;
    // A plain container reports tabIndex -1 without being focusable;
    // only an explicit tabindex attribute makes it a focus target.
    const hasTabindex =
      typeof target.getAttribute === "function" &&
      target.getAttribute("tabindex") !== null;
    if (!hasTabindex && typeof target.setAttribute === "function") {
      target.setAttribute("tabindex", "-1");
    }
    try {
      target.focus({ preventScroll: true });
    } catch {
      target.focus();
    }
  };
  const announceLoading = () => {
    // The cover itself is not a live region: announcing the whole card
    // would repeat the wordmark with every stage.
    element.removeAttribute("role");
    element.removeAttribute("aria-live");
    element.setAttribute("aria-busy", "true");
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.setAttribute("aria-atomic", "true");
  };

  announceLoading();

  // Critical first paint centers the card inline (text-align/padding-top)
  // before any sheet loads. Once the themed sheets are live their grid
  // centers the card, and the inline padding would push it below center
  // for the whole boot; hand centering to the sheet. When the sheets are
  // what failed (no grid), the inline centering stays for the failure.
  try {
    const view = element.ownerDocument?.defaultView;
    if (view && element.style
      && view.getComputedStyle(element).display === "grid") {
      element.style.paddingTop = "";
      element.style.textAlign = "";
    }
  } catch { /* the inline critical paint still covers */ }

  const setStage = (message) => {
    if (finished) return false;
    const text = String(message ?? "").trim();
    if (!text) return false;
    announceLoading();
    const coveredRoot = root();
    if (coveredRoot) {
      coveredRoot.removeAttribute("inert");
      if ("inert" in coveredRoot) coveredRoot.inert = false;
    }
    status.textContent = text;
    element.dataset.state = "loading";
    return true;
  };

  return Object.freeze({
    setStage,
    ready() {
      if (finished) return false;
      finished = true;
      const coveredRoot = root();
      if (coveredRoot) {
        coveredRoot.removeAttribute("inert");
        if ("inert" in coveredRoot) coveredRoot.inert = false;
      }
      // Hand focus over before hiding: a focused node inside a hidden,
      // aria-hidden cover loses focus to the document body.
      if (focusInsideBoot()) {
        if (coveredRoot) focusElement(coveredRoot);
        else if (typeof documentObject.activeElement?.blur === "function") {
          documentObject.activeElement.blur();
        }
      }
      element.setAttribute("aria-busy", "false");
      element.dataset.state = "ready";
      element.setAttribute("aria-hidden", "true");
      element.hidden = true;
      return true;
    },
    fail(message = "OrdaX") {
      if (finished) return false;
      const text = String(message ?? "").trim() || "OrdaX";
      // If the linked sheets are what failed, the boot screen itself is
      // unstyled: apply the critical cover inline so the named failure
      // stays readable instead of leaving unstyled controls visible.
      // When the sheets loaded, computed position is already fixed and
      // the themed sheet keeps full authority.
      try {
        const view = element.ownerDocument?.defaultView;
        if (view && view.getComputedStyle(element).position !== "fixed") {
          Object.assign(element.style, {
            position: "fixed", inset: "0", zIndex: "10000", display: "grid",
            placeItems: "center", background: "#f4f2ed", color: "#1c1a17",
            fontFamily: "system-ui, sans-serif", textAlign: "center",
          });
        }
      } catch { /* the named failure below still applies */ }
      element.removeAttribute("role");
      element.removeAttribute("aria-live");
      element.setAttribute("aria-busy", "false");
      // Escalate the region before writing the message so the failure
      // is announced assertively, not queued behind polite stages.
      status.setAttribute("role", "alert");
      status.setAttribute("aria-live", "assertive");
      status.setAttribute("aria-atomic", "true");
      status.textContent = text;
      element.dataset.state = "error";
      element.hidden = false;
      element.removeAttribute("aria-hidden");
      const coveredRoot = root();
      if (coveredRoot) {
        coveredRoot.setAttribute("inert", "");
        if ("inert" in coveredRoot) coveredRoot.inert = true;
      }
      if (!focusInsideBoot()) focusElement(element);
      return true;
    },
    isFinished() {
      return finished;
    },
  });
}
