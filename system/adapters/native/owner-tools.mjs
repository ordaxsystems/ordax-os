import { hasNativeHostBridge, postNativeHostMessage } from "./host-bridge.mjs";

const TOOLS = Object.freeze([
  {
    id: "browser", label: "Internet", command: "owner-browser.open",
    icon: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  },
  {
    id: "remote-access", label: "Acesso remoto", command: "owner-remote-access.open",
    icon: '<path d="M8 12a4 4 0 0 1 4-4h3a4 4 0 0 1 0 8h-1M16 12a4 4 0 0 1-4 4H9a4 4 0 0 1 0-8h1"/>',
  },
]);

// Dock buttons for the host's Owner Development windows. The host announces
// them, so profiles without those windows never show a dead button.
export function mountOwnerToolShortcuts(windowRef, root) {
  if (!hasNativeHostBridge(windowRef)) return () => {};
  const onHostEvent = (event) => {
    if (event?.detail?.type !== "owner-tools.available") return;
    const dock = root.querySelector(".ordax-dock-shortcuts");
    if (!dock) return;
    for (const tool of TOOLS) {
      if (dock.querySelector(`[data-owner-tool="${tool.id}"]`)) continue;
      const button = windowRef.document.createElement("button");
      button.type = "button";
      button.className = "ordax-dock-shortcut";
      button.dataset.ownerTool = tool.id;
      button.title = tool.label;
      button.setAttribute("aria-label", tool.label);
      button.innerHTML = `<span class="ordax-rail-icon"><svg viewBox="0 0 24 24" aria-hidden="true">${tool.icon}</svg></span>`;
      button.addEventListener("click", () => postNativeHostMessage(windowRef, { type: tool.command }));
      dock.append(button);
    }
  };
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  return () => windowRef.removeEventListener("ordax-browser-host", onHostEvent);
}
