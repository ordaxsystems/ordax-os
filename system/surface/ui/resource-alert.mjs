// The one place that is always in sight, also over the browser: when the
// computer runs short of something, the bar says it and leads to who uses it.
export function mountResourceAlert(root, { alerts, localization }) {
  const tray = root.querySelector(".meridian-taskbar-end");
  if (!tray) return null;
  const button = root.ownerDocument.createElement("button");
  button.type = "button";
  button.className = "ordax-tray-item ordax-resource-alert";
  button.dataset.launchApp = "system";
  button.hidden = true;
  tray.prepend(button);
  const render = () => {
    const worst = alerts.getSnapshot().active[0] ?? null;
    button.hidden = worst === null;
    if (worst === null) return;
    const text = localization.translate(`resources.${worst.kind}.${worst.level}.title`);
    if (button.textContent !== text) button.textContent = text;
    button.dataset.level = worst.level;
    button.dataset.appTarget = worst.kind === "storage" ? "storage" : "performance";
    button.title = localization.translate("resources.tray.open");
  };
  const unsubscribe = [alerts.subscribe(render), localization.subscribe?.(render)];
  render();
  return Object.freeze({
    destroy() {
      for (const stop of unsubscribe) stop?.();
      button.remove();
    },
  });
}
