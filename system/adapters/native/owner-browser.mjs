import { hasNativeHostBridge, postNativeHostMessage } from "./host-bridge.mjs";

const ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>';

// Dock button for the host's plain Owner Development browser window. The host
// announces it, so profiles without that window never show a dead button.
export function mountOwnerBrowserShortcut(windowRef, root) {
  if (!hasNativeHostBridge(windowRef)) return () => {};
  const onHostEvent = (event) => {
    if (event?.detail?.type !== "owner-browser.available") return;
    const dock = root.querySelector(".ordax-dock-shortcuts");
    if (!dock || dock.querySelector("[data-owner-browser]")) return;
    const button = windowRef.document.createElement("button");
    button.type = "button";
    button.className = "ordax-dock-shortcut";
    button.dataset.ownerBrowser = "";
    button.title = "Internet";
    button.setAttribute("aria-label", "Internet");
    button.innerHTML = `<span class="ordax-rail-icon">${ICON}</span>`;
    button.addEventListener("click", () => {
      postNativeHostMessage(windowRef, { type: "owner-browser.open" });
    });
    dock.append(button);
  };
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  return () => windowRef.removeEventListener("ordax-browser-host", onHostEvent);
}
