import {
  assertPowerActionsPort,
  isPowerActionSupported,
  validatePowerActionsSnapshot,
} from "../../contracts/power-actions.mjs";
import { assertSurfaceRenderLifecycle } from "../../contracts/surface-render-lifecycle.mjs";
import { assertUpdateStatusPort } from "../../contracts/update-status.mjs";
import { focusMenuEdge, moveMenuFocus } from "../../services/surface/menu-navigation.mjs";

const ACTIONS = Object.freeze([
  Object.freeze({
    id: "restart",
    labelMessageId: "power.controls.restart.label",
    confirmingMessageId: "power.controls.restart.confirm",
    pendingMessageId: "power.controls.restart.pending",
    descriptionMessageId: "power.controls.restart.description",
    confirmationMessageId: "power.controls.restart.confirmation",
    requestMessageId: "power.controls.request.restart",
    mark: "↻",
  }),
  Object.freeze({
    id: "suspend",
    labelMessageId: "power.controls.suspend.label",
    confirmingMessageId: "power.controls.suspend.confirm",
    pendingMessageId: "power.controls.suspend.pending",
    descriptionMessageId: "power.controls.suspend.description",
    confirmationMessageId: "power.controls.suspend.confirmation",
    requestMessageId: "power.controls.request.suspend",
    mark: "☾",
  }),
  // Rendered only when the host advertises the hibernate capability in
  // supportedActions (availableActions filters by it); without usable
  // swap/resume the host never advertises it, so it never appears.
  Object.freeze({
    id: "hibernate",
    labelMessageId: "power.controls.hibernate.label",
    confirmingMessageId: "power.controls.hibernate.confirm",
    pendingMessageId: "power.controls.hibernate.pending",
    descriptionMessageId: "power.controls.hibernate.description",
    confirmationMessageId: "power.controls.hibernate.confirmation",
    requestMessageId: "power.controls.request.hibernate",
    mark: "❄",
  }),
  Object.freeze({
    id: "shutdown",
    labelMessageId: "power.controls.shutdown.label",
    confirmingMessageId: "power.controls.shutdown.confirm",
    pendingMessageId: "power.controls.shutdown.pending",
    descriptionMessageId: "power.controls.shutdown.description",
    confirmationMessageId: "power.controls.shutdown.confirmation",
    requestMessageId: "power.controls.request.shutdown",
    mark: "⏻",
  }),
]);

const POWER_ACTION_SETTLE_MS = 30000;

function node(documentObject, tag, className, text) {
  const element = documentObject.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// Drawn, not typed: the system fonts have no U+23FB and showed an empty box.
function powerIcon(documentObject) {
  const icon = node(documentObject, "span", "ordax-rail-icon ordax-rail-power-icon");
  icon.setAttribute("aria-hidden", "true");
  const svgNamespace = "http://www.w3.org/2000/svg";
  const svg = documentObject.createElementNS?.(svgNamespace, "svg");
  if (!svg) return icon;
  svg.setAttribute("viewBox", "0 0 24 24");
  const path = documentObject.createElementNS(svgNamespace, "path");
  path.setAttribute("d", "M12 3v9M6.6 6.6a7.6 7.6 0 1 0 10.8 0");
  svg.append(path);
  icon.append(svg);
  return icon;
}

export function mountPowerControls(root, powerActions = null, surfaceLifecycle = null, updateStatusPort = null) {
  if (!(root instanceof Element)) {
    throw new TypeError("Power controls root must be a DOM Element");
  }
  if (powerActions === null) {
    return Object.freeze({ destroy() {} });
  }

  const port = assertPowerActionsPort(powerActions);
  const updatePort = updateStatusPort === null ? null : assertUpdateStatusPort(updateStatusPort);
  const lifecycle = assertSurfaceRenderLifecycle(surfaceLifecycle);
  const localization = lifecycle.localization;
  const t = localization.translate;
  let snapshot = validatePowerActionsSnapshot(port.getSnapshot());
  const documentObject = root.ownerDocument;
  const shell = root.querySelector("[data-ordax-shell]");
  const slot = root.querySelector("[data-power-slot]");
  if (!shell || !slot) {
    throw new Error("Surface power controls require the shared shell power slot");
  }

  // A valid Native port can become authorized after the Surface mounts.
  // Keep the one subscription alive even when no action is initially exposed.
  const availableActions = () => ACTIONS.filter((item) => isPowerActionSupported(snapshot, item.id));

  const toggle = node(documentObject, "button", "ordax-rail-button ordax-rail-power");
  toggle.type = "button";
  toggle.dataset.powerToggle = "";
  toggle.setAttribute("aria-expanded", "false");
  toggle.setAttribute("aria-haspopup", "dialog");
  toggle.setAttribute("aria-controls", "ordax-power-menu");
  toggle.setAttribute("aria-label", t("power.controls.open"));
  toggle.append(
    powerIcon(documentObject),
    node(documentObject, "span", "ordax-power-toggle-label", t("power.controls.toggle")),
  );
  slot.append(toggle);

  const overlay = node(documentObject, "div", "ordax-launcher ordax-power-menu");
  overlay.id = "ordax-power-menu";
  overlay.dataset.powerMenu = "";
  overlay.hidden = true;
  const panel = node(documentObject, "div", "ordax-launcher-panel");
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", t("power.controls.dialog"));
  const heading = node(documentObject, "div", "ordax-launcher-heading");
  const headingTitle = node(documentObject, "span", "", t("power.controls.heading"));
  const headingDetail = node(documentObject, "small", "", t("power.controls.hostAction"));
  heading.append(headingTitle, headingDetail);
  const grid = node(documentObject, "div", "ordax-launcher-grid");
  const status = node(documentObject, "p", "ordax-empty", "");
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  panel.append(heading, grid, status);
  overlay.append(panel);
  shell.append(overlay);

  let open = false;
  let confirming = null;
  let pending = null;
  let messageId = null;
  let lastPowerReceipt = updatePort?.getSnapshot()?.hostPower ?? null;
  if (lastPowerReceipt?.lastStatus === "failed") messageId = "power.controls.failed";
  let observedCurrentRequest = false;
  let resetTimer = null;
  let actionOrdinal = 0;
  let destroyed = false;

  const captureFocusedAction = () => {
    if (!open) return null;
    const activeElement = documentObject.activeElement;
    const button = activeElement?.closest?.("[data-power-action]");
    if (!button || !grid.contains(button)) return null;
    return button.dataset.powerAction ?? null;
  };

  const restoreFocusedAction = (actionId) => {
    if (!open || !actionId) return;
    const button = Array.from(grid.querySelectorAll("[data-power-action]"))
      .find((candidate) => candidate.dataset.powerAction === actionId) ?? null;
    if (button && !button.disabled) {
      button.focus({ preventScroll: true });
      return;
    }
    toggle.focus({ preventScroll: true });
  };

  const render = () => {
    const focusedAction = captureFocusedAction();
    const actions = availableActions();
    const available = actions.length > 0;
    if (!available) open = false;
    toggle.hidden = !available;
    toggle.disabled = !available || pending !== null;
    overlay.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", t("power.controls.open"));
    toggle.querySelector(".ordax-power-toggle-label").textContent = t("power.controls.toggle");
    panel.setAttribute("aria-label", t("power.controls.dialog"));
    headingTitle.textContent = t("power.controls.heading");
    headingDetail.textContent = t("power.controls.hostAction");
    grid.replaceChildren();
    for (const item of actions) {
      const button = node(documentObject, "button", "ordax-launcher-app");
      button.type = "button";
      button.dataset.powerAction = item.id;
      button.disabled = pending !== null;
      const copy = node(documentObject, "span", "ordax-launcher-app-copy");
      const labelMessageId = pending === item.id
        ? item.pendingMessageId
        : confirming === item.id
          ? item.confirmingMessageId
          : item.labelMessageId;
      copy.append(
        node(documentObject, "strong", "", t(labelMessageId)),
        node(documentObject, "small", "", t(item.descriptionMessageId)),
      );
      button.append(node(documentObject, "span", "ordax-app-mark", item.mark), copy);
      grid.append(button);
    }
    const renderedMessage = messageId ? t(messageId) : "";
    status.textContent = renderedMessage;
    status.hidden = renderedMessage.length === 0;
    restoreFocusedAction(focusedAction);
  };

  const clearResetTimer = () => {
    if (resetTimer !== null) {
      globalThis.clearTimeout(resetTimer);
      resetTimer = null;
    }
  };

  const invoke = (action) => {
    if (destroyed || pending !== null || !isPowerActionSupported(snapshot, action)) return;
    const descriptor = ACTIONS.find((item) => item.id === action);
    if (!descriptor) return;

    if (confirming !== action) {
      confirming = action;
      messageId = descriptor.confirmationMessageId;
      render();
      // The safe choice owns initial focus: a stray Enter must cancel
      // (close the menu), never execute restart/shutdown.
      toggle.focus({ preventScroll: true });
      return;
    }

    const ordinal = ++actionOrdinal;
    confirming = null;
    pending = action;
    observedCurrentRequest = false;
    // A stale failure for the same action is not proof that this request failed.
    lastPowerReceipt = updatePort?.getSnapshot()?.hostPower ?? null;
    messageId = descriptor.requestMessageId;
    render();
    Promise.resolve()
      .then(() => port.execute(action))
      .then(() => {
        if (destroyed || ordinal !== actionOrdinal) return;
        messageId = "power.controls.accepted";
        render();
        clearResetTimer();
        resetTimer = globalThis.setTimeout(() => {
          if (destroyed || ordinal !== actionOrdinal) return;
          pending = null;
          messageId = lastPowerReceipt?.lastAction === action && lastPowerReceipt?.lastStatus === "failed"
            ? "power.controls.failed" : "power.controls.accepted";
          render();
        }, POWER_ACTION_SETTLE_MS);
      })
      .catch(() => {
        if (destroyed || ordinal !== actionOrdinal) return;
        pending = null;
        messageId = "power.controls.failed";
        render();
      });
  };

  // One dismissal path for toggle, outside click and Escape. Hiding the
  // overlay while keyboard focus sits on an action inside it drops focus
  // to <body>; return it to the toggle that owns the panel. Focus already
  // moved to another control (outside click on a focusable) is left alone.
  const closeMenu = ({ restoreFocus = false } = {}) => {
    if (!open) return;
    const focusInside = overlay.contains(documentObject.activeElement);
    open = false;
    confirming = null;
    messageId = null;
    render();
    if ((restoreFocus || focusInside) && !toggle.hidden && !toggle.disabled) {
      toggle.focus({ preventScroll: true });
    }
  };

  const onToggle = () => {
    if (pending !== null || availableActions().length === 0) return;
    if (open) {
      closeMenu();
      return;
    }
    open = true;
    render();
  };

  const onRootClick = (event) => {
    if (event.target.closest("[data-power-toggle]")) {
      onToggle();
      return;
    }
    const actionButton = event.target.closest("[data-power-action]");
    if (actionButton) {
      invoke(actionButton.dataset.powerAction);
      return;
    }
    if (open && !event.target.closest("[data-power-menu]")) {
      // An armed destructive confirmation (or an action already in flight)
      // is a modal decision: an outside click must not dismiss it or
      // silently disarm it. Explicit paths remain: toggle, Escape, or
      // confirming the action itself.
      if (confirming !== null || pending !== null) return;
      closeMenu();
    }
  };

  const onRootKeyDown = (event) => {
    if (event.key === "Escape") {
      if (!open || pending !== null) return;
      // Escape closes only the top layer. This menu owns the key only when
      // focus/target is inside it (or on its toggle); when another overlay
      // above it has focus, that layer's Escape must not close power too.
      // Capture phase + stopPropagation keep the same Escape from also
      // reaching the bubble-phase launcher/navigation handlers on root.
      if (!overlay.contains(event.target) && !toggle.contains(event.target)) return;
      event.preventDefault();
      event.stopPropagation();
      closeMenu({ restoreFocus: true });
      return;
    }
    // ArrowDown/ArrowUp on the toggle open the menu onto its first/last
    // action; inside the menu they (and Home/End) move between actions.
    // Consumed keys stop here so dock/launcher handlers never also act.
    if (toggle.contains(event.target) && !event.altKey && !event.ctrlKey && !event.metaKey
      && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      if (pending !== null || availableActions().length === 0) return;
      event.preventDefault();
      event.stopPropagation();
      if (!open) {
        open = true;
        render();
      }
      focusMenuEdge(overlay, "[data-power-action]",
        event.key === "ArrowUp" ? "last" : "first");
      return;
    }
    if (open && overlay.contains(event.target)
      && moveMenuFocus(event, overlay, "[data-power-action]")) {
      event.stopPropagation();
    }
  };

  const onRootFocusIn = (event) => {
    // Sequential focus leaving the non-modal menu closes it, exactly like a
    // click outside; it must not stay open over the focused control. Focus
    // on the toggle itself (Shift+Tab back) keeps it open, and closing never
    // moves focus — it already sits where the user put it. An armed
    // destructive confirmation (or an action in flight) is a modal decision
    // and, like an outside click, focus departure must not dismiss it.
    if (!open || confirming !== null || pending !== null) return;
    if (overlay.contains(event.target) || toggle.contains(event.target)) return;
    closeMenu();
  };

  root.addEventListener("click", onRootClick);
  root.addEventListener("keydown", onRootKeyDown, true);
  root.addEventListener("focusin", onRootFocusIn);
  const unsubscribe = port.subscribe((nextSnapshot) => {
    if (destroyed) return;
    const focused = documentObject.activeElement;
    const focusWillBeHidden = focused === toggle || (open && overlay.contains(focused));
    snapshot = validatePowerActionsSnapshot(nextSnapshot);
    if (availableActions().length === 0) {
      open = false;
      confirming = null;
      // A request already accepted by the Host is not canceled by the
      // loss of presentation authority. Never re-enable its action here.
      if (pending === null) messageId = null;
    } else if (confirming !== null && !isPowerActionSupported(snapshot, confirming)) {
      confirming = null;
      messageId = null;
    }
    render();
    if (toggle.hidden && focusWillBeHidden) {
      root.querySelector("[data-workspace]")?.focus({ preventScroll: true });
    }
  });
  const unsubscribePowerStatus = updatePort?.subscribe((nextSnapshot) => {
    if (destroyed) return;
    lastPowerReceipt = nextSnapshot?.hostPower ?? null;
    if (pending !== null && lastPowerReceipt?.lastAction === pending) {
      if (["pending", "stopping", "syncing", "rebooting", "powering-off"].includes(lastPowerReceipt.lastStatus)) {
        observedCurrentRequest = true;
      } else if (lastPowerReceipt.lastStatus === "failed" && observedCurrentRequest) {
        clearResetTimer();
        pending = null;
        observedCurrentRequest = false;
        messageId = "power.controls.failed";
        render();
      }
    } else if (pending === null && lastPowerReceipt?.lastStatus === "failed") {
      // The Surface can have restarted after Guardian aborted a power request.
      // Reflect its durable failure instead of claiming the host is still busy.
      messageId = "power.controls.failed";
      render();
    }
  });
  const unsubscribeLocalization = localization.subscribe(() => render());
  render();

  return Object.freeze({
    destroy() {
      destroyed = true;
      actionOrdinal += 1;
      clearResetTimer();
      unsubscribeLocalization?.();
      unsubscribePowerStatus?.();
      unsubscribe?.();
      root.removeEventListener("click", onRootClick);
      root.removeEventListener("keydown", onRootKeyDown, true);
      root.removeEventListener("focusin", onRootFocusIn);
      overlay.remove();
      toggle.remove();
    },
  });
}
