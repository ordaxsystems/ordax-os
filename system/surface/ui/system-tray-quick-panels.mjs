const PANEL_SELECTOR = "[data-quick-panel]";

export function mountSystemTrayQuickPanels(root) {
  if (!(root instanceof Element)) {
    throw new TypeError("System tray quick panels require a Surface root Element");
  }

  // Panels and triggers are resolved live, never snapshotted at mount:
  // the notification center is lazy (mounted after first paint, after this
  // controller) and home actions create triggers dynamically. A mount-time
  // snapshot made the notification bell a dead button in Native — its
  // panel was unknown here, so open() returned without opening anything.
  const panels = () => Array.from(root.querySelectorAll(PANEL_SELECTOR));
  const triggers = () => Array.from(root.querySelectorAll("[data-quick-panel-toggle]"));
  if (panels().length === 0 || triggers().length === 0) {
    throw new Error("System tray quick panels require triggers and panels");
  }

  let activeId = null;
  let restoreFocus = null;

  const panelFor = (id) =>
    panels().find((panel) => panel.dataset.quickPanel === id) ?? null;

  // One panel can have several triggers (home action, status row, tray item).
  // Every trigger names the same dialog, so every trigger must carry the same
  // expanded state; updating only the first made the others lie.
  const syncTriggers = (id, expanded) => {
    for (const trigger of triggers()) {
      if (trigger.dataset.quickPanelToggle !== id) continue;
      trigger.setAttribute("aria-haspopup", "dialog");
      trigger.setAttribute("aria-expanded", String(expanded));
    }
  };
  for (const trigger of triggers()) {
    syncTriggers(trigger.dataset.quickPanelToggle, false);
  }

  const usableTrigger = (trigger) =>
    trigger instanceof HTMLElement
    && trigger.isConnected
    && !trigger.hidden
    && !trigger.disabled
    && !trigger.closest("[hidden]");

  const close = ({ restore = true } = {}) => {
    if (activeId === null) return;
    const previousId = activeId;
    activeId = null;
    const panel = panelFor(previousId);
    if (panel) {
      panel.dispatchEvent(new CustomEvent("ordax:quick-panel-close", { bubbles: false }));
      panel.hidden = true;
      panel.dataset.open = "false";
    }
    syncTriggers(previousId, false);
    // Hiding a panel that still holds focus drops focus to <body> in the
    // browser, whatever closed it (outside click, switch, destroy). Rescue
    // it to the trigger even when the close itself does not restore focus.
    const focusInside = panel?.contains(root.ownerDocument?.activeElement);
    if (restore || focusInside) {
      if (usableTrigger(restoreFocus)) {
        restoreFocus.focus({ preventScroll: true });
      } else {
        // A tray item can disappear while its panel is open (e.g. battery
        // detection). Never move keyboard focus to a hidden or removed item.
        root.querySelector("[data-workspace]")?.focus({ preventScroll: true });
      }
    }
    restoreFocus = null;
  };

  const open = (id, trigger) => {
    const panel = panelFor(id);
    if (!panel || !usableTrigger(trigger)) return;
    if (activeId === id) {
      close();
      return;
    }
    close({ restore: false });
    activeId = id;
    restoreFocus = trigger instanceof HTMLElement ? trigger : null;
    panel.hidden = false;
    panel.dataset.open = "true";
    syncTriggers(id, true);
    panel.dispatchEvent(new CustomEvent("ordax:quick-panel-open", { bubbles: false }));
    // Land on the panel's first real control, not its close button: opening
    // a drawer must announce and reach its content, not only its dismissal.
    const focusTarget = panel.querySelector("[data-quick-panel-autofocus]")
      ?? Array.from(panel.querySelectorAll(
        "button, input, select, textarea, a[href], [tabindex]",
      )).find((node) => !node.hasAttribute("data-quick-panel-close")
        && !node.hidden && !node.disabled && node.tabIndex >= 0)
      ?? panel.querySelector("[data-quick-panel-close]");
    focusTarget?.focus?.({ preventScroll: true });
  };

  const onClick = (event) => {
    const trigger = event.target.closest("[data-quick-panel-toggle]");
    if (trigger && root.contains(trigger)) {
      event.preventDefault();
      // Do not stop propagation: the trigger click is also the outside
      // click that dismisses every other transient layer (launcher,
      // navigation, area menu, power menu, Space switcher). Swallowing
      // it left those layers open — the power menu, appended after the
      // quick-panel layer at the same z-index, even painted above the
      // panel that had just taken focus, confirmation still armed.
      open(trigger.dataset.quickPanelToggle, trigger);
      return;
    }

    const closeButton = event.target.closest("[data-quick-panel-close]");
    if (closeButton && root.contains(closeButton)) {
      event.preventDefault();
      close();
      return;
    }

    if (
      activeId !== null
      && !event.target.closest(PANEL_SELECTOR)
      && !event.target.closest("[data-quick-panel-toggle]")
    ) {
      close({ restore: false });
    }
  };

  const onKeyDown = (event) => {
    if (event.key === "Escape" && activeId !== null) {
      const panel = panelFor(activeId);
      // Any of the panel's triggers counts, not only the first mounted one:
      // focus can legitimately sit on a later trigger (Shift+Tab back).
      const onTrigger = event.target.closest?.("[data-quick-panel-toggle]")
        ?.dataset.quickPanelToggle === activeId;
      // Another overlay (notably Ctrl+K or the launcher) may have keyboard
      // focus while a tray panel is still open. Do not close it or steal focus.
      if (!panel?.contains(event.target) && !onTrigger) return;
      event.preventDefault();
      close();
    }
  };

  const onFocusIn = (event) => {
    // Sequential focus leaving the non-modal panel closes it, exactly like a
    // click outside; it must not stay open over the focused control. Focus
    // on one of the panel's own triggers (Shift+Tab back) keeps it open, and
    // closing never restores focus — it already sits where the user put it.
    if (activeId === null) return;
    const panel = panelFor(activeId);
    if (panel?.contains(event.target)) return;
    if (event.target.closest?.("[data-quick-panel-toggle]")?.dataset.quickPanelToggle === activeId) return;
    close({ restore: false });
  };

  root.addEventListener("click", onClick, true);
  root.addEventListener("keydown", onKeyDown);
  root.addEventListener("focusin", onFocusIn);

  return Object.freeze({
    close,
    destroy() {
      close({ restore: false });
      root.removeEventListener("click", onClick, true);
      root.removeEventListener("keydown", onKeyDown);
      root.removeEventListener("focusin", onFocusIn);
    },
  });
}
