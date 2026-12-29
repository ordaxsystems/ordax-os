import {
  assertLocalSessionPort,
  validateLocalSessionSnapshot,
} from "../../contracts/local-session.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { trapModalKeyboardFocus } from "./first-run-keyboard-focus.mjs";
import { attachOnScreenKeyboard } from "./osk.mjs";

export function mountLocalSessionLock(
  root,
  localSession,
  surfaceLifecycle,
  { documentObject = root?.ownerDocument ?? globalThis.document } = {},
) {
  if (!(root instanceof Element)) {
    throw new TypeError("Local session lock requires the Surface root Element");
  }
  const port = assertLocalSessionPort(localSession);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const localization = lifecycle.localization;
  const t = localization.translate;
  attachOnScreenKeyboard(documentObject, { translate: t });
  let snapshot = validateLocalSessionSnapshot(port.getSnapshot());
  let overlay = null;
  let pending = false;
  // Each locked -> unlocked -> locked cycle is a different visual session.
  // A prior unlock completion must not mutate the next lock screen.
  let attemptRevision = 0;
  let messageId = null;
  let destroyed = false;
  // The lock is a security boundary for the whole document, not only the
  // Surface root: First Run, boot and portal content are body siblings of
  // the root, so shielding the root alone leaves them visible, interactive
  // and exposed to assistive technology while locked. Shield every body
  // child except the lock overlay itself, including siblings mounted after
  // locking, and restore each element's prior state on unlock.
  const shielded = new Map();
  let shieldObserver = null;

  const shieldElement = (element) => {
    // The on-screen keyboard is part of the lock itself: shielding it
    // (inert + aria-hidden) left owners with a bad physical keyboard
    // unable to type the PIN. It only types into the focused field,
    // and focus is trapped in the overlay while locked.
    if (!(element instanceof Element) || element === overlay
        || element.classList?.contains("ordax-osk")
        || shielded.has(element)) return;
    shielded.set(element, {
      inert: element.inert,
      ariaHidden: element.getAttribute("aria-hidden"),
    });
    element.inert = true;
    element.setAttribute("aria-hidden", "true");
  };

  const shieldDocument = () => {
    shieldElement(root);
    for (const child of documentObject.body?.children ?? []) shieldElement(child);
    const Observer = documentObject.defaultView?.MutationObserver
      ?? globalThis.MutationObserver;
    if (!shieldObserver && documentObject.body
        && typeof Observer === "function") {
      shieldObserver = new Observer((records) => {
        if (destroyed || snapshot.state !== "locked") return;
        for (const record of records) {
          for (const node of record.addedNodes) shieldElement(node);
        }
      });
      shieldObserver.observe(documentObject.body, { childList: true });
    }
  };

  const restoreDocument = () => {
    shieldObserver?.disconnect();
    shieldObserver = null;
    for (const [element, previous] of shielded) {
      element.inert = previous.inert;
      if (previous.ariaHidden === null) element.removeAttribute("aria-hidden");
      else element.setAttribute("aria-hidden", previous.ariaHidden);
    }
    shielded.clear();
  };

  const removeOverlay = () => {
    overlay?.remove();
    overlay = null;
    restoreDocument();
  };

  const render = ({ preserveSecret = false } = {}) => {
    if (destroyed) return;
    if (snapshot.state !== "locked") {
      removeOverlay();
      return;
    }
    if (!overlay) {
      overlay = documentObject.createElement("section");
      overlay.className = "ordax-local-session-lock";
      overlay.setAttribute("role", "dialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-labelledby", "ordax-local-session-lock-title");
      documentObject.body.append(overlay);
    }
    shieldDocument();

    const previousInput = preserveSecret
      ? overlay.querySelector("[data-local-session-secret]")
      : null;
    const secretState = previousInput instanceof HTMLInputElement
      ? {
          value: previousInput.value,
          selectionStart: previousInput.selectionStart,
          selectionEnd: previousInput.selectionEnd,
          focused: documentObject.activeElement === previousInput,
        }
      : null;

    const recoveryOpen = overlay.querySelector("details")?.open === true;
    overlay.replaceChildren();
    const card = documentObject.createElement("main");
    card.className = "ordax-local-session-lock-card";
    const ring = documentObject.createElement("span");
    ring.className = "ordax-ring";
    ring.setAttribute("aria-hidden", "true");
    const title = documentObject.createElement("h1");
    title.id = "ordax-local-session-lock-title";
    title.textContent = t("localSession.lock.title");
    const copy = documentObject.createElement("p");
    copy.textContent = t("localSession.lock.description");
    const form = documentObject.createElement("form");
    // The Surface owns validation feedback: native required/minLength
    // would block submit with the host bubble (host locale, no live
    // region) and the localized message below would never run.
    form.noValidate = true;
    form.className = "ordax-local-session-lock-form";
    form.dataset.localSessionUnlockForm = "";
    const label = documentObject.createElement("label");
    const labelText = documentObject.createElement("span");
    labelText.className = "ordax-lock-sr-only";
    labelText.textContent = t("localSession.lock.secretLabel");
    const input = documentObject.createElement("input");
    input.type = "password";
    input.autocomplete = "current-password";
    input.minLength = 6;
    input.maxLength = 128;
    input.required = true;
    input.dataset.localSessionSecret = "";
    input.disabled = pending;
    if (secretState && !pending) {
      input.value = secretState.value;
      if (
        secretState.selectionStart !== null
        && secretState.selectionEnd !== null
      ) {
        input.setSelectionRange(
          secretState.selectionStart,
          secretState.selectionEnd,
        );
      }
    }
    label.append(labelText, input);
    const button = documentObject.createElement("button");
    button.type = "submit";
    button.textContent = pending
      ? t("localSession.lock.action.verifying")
      : t("localSession.lock.action.unlock");
    button.disabled = pending;
    form.append(label, button);
    const status = documentObject.createElement("p");
    status.className = "ordax-local-session-lock-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.textContent = messageId ? t(messageId) : "";
    const recovery = documentObject.createElement("details");
    recovery.className = "ordax-local-session-lock-recovery";
    recovery.open = recoveryOpen;
    const recoverySummary = documentObject.createElement("summary");
    recoverySummary.textContent = t("localSession.lock.forgot");
    const recoveryHint = documentObject.createElement("p");
    recoveryHint.dataset.localSessionRecoveryHint = "";
    // Owner-device hint: the same field accepts the recovery code derived
    // from the owner's seeded key, and the MCP agent can restart the
    // Surface without the keyboard.
    recoveryHint.textContent = t("localSession.lock.recoveryHint");
    recovery.append(recoverySummary, recoveryHint);
    card.append(ring, title, copy, form, status, recovery);
    overlay.append(card);

    queueMicrotask(() => {
      if (destroyed || input.disabled || snapshot.state !== "locked"
          || !overlay?.contains(input)) return;
      if (!secretState || secretState.focused || !documentObject.activeElement) {
        input.focus();
      }
    });
  };

  const onSubmit = (event) => {
    const form = event.target.closest?.("[data-local-session-unlock-form]");
    if (!form || !overlay?.contains(form)) return;
    // Own the submit before any guard: a submit during pending must
    // never fall through to native navigation away from the lock.
    event.preventDefault();
    if (pending) return;
    const input = form.querySelector("[data-local-session-secret]");
    if (!(input instanceof HTMLInputElement)) return;
    let secret = input.value;
    input.value = "";
    if (secret.length < 6) {
      secret = "";
      messageId = "localSession.lock.message.minLength";
      render();
      return;
    }
    const revision = ++attemptRevision;
    pending = true;
    messageId = null;
    render();
    const operationSecret = secret;
    secret = "";
    void port.unlock(operationSecret).catch((error) => {
      if (destroyed || revision !== attemptRevision || snapshot.state !== "locked") return;
      messageId = error?.status === 429
        ? "localSession.lock.message.rateLimited"
        : "localSession.lock.message.incorrect";
    }).finally(() => {
      if (destroyed || revision !== attemptRevision || snapshot.state !== "locked") return;
      pending = false;
      render();
    });
  };

  // Unlike a normal page, a locked Surface is a modal security boundary.
  // Keep keyboard traversal on the unlock controls, even if focus begins
  // outside the overlay or the UI has been rebuilt for a locale change.
  const onKeyDown = (event) => {
    if (destroyed || snapshot.state !== "locked" || !overlay) return;
    trapModalKeyboardFocus(event, overlay, documentObject.activeElement);
  };

  documentObject.addEventListener("submit", onSubmit);
  documentObject.addEventListener("keydown", onKeyDown, true);
  const unsubscribeSession = port.subscribe((next) => {
    const previousState = snapshot.state;
    snapshot = validateLocalSessionSnapshot(next);
    if (snapshot.state !== previousState) {
      // The OS port is the lock authority. On an actual state transition,
      // revoke pending visual attempts before rendering the new context.
      attemptRevision += 1;
      pending = false;
      messageId = null;
    } else if (snapshot.state !== "locked") {
      messageId = null;
    }
    render();
  });
  const unsubscribeLocalization = localization.subscribe(() => {
    render({ preserveSecret: true });
  });
  render();

  return Object.freeze({
    destroy() {
      if (destroyed) return;
      destroyed = true;
      attemptRevision += 1;
      unsubscribeSession();
      unsubscribeLocalization();
      documentObject.removeEventListener("keydown", onKeyDown, true);
      documentObject.removeEventListener("submit", onSubmit);
      removeOverlay();
    },
  });
}
