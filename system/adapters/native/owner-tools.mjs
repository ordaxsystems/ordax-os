import { hasNativeHostBridge, postNativeHostMessage } from "./host-bridge.mjs";

const TOOLS = Object.freeze([
  {
    id: "files", label: "Arquivos", command: "owner-files.open",
    icon: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  },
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
export function mountOwnerToolShortcuts(windowRef, root, { getTimeZone = () => "UTC" } = {}) {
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
      button.innerHTML = `<span class="ordax-rail-icon"><svg viewBox="0 0 24 24" aria-hidden="true">${tool.icon}</svg></span><span>${tool.label}</span>`;
      button.addEventListener("click", () => postNativeHostMessage(windowRef,
        tool.id === "files" ? { type: tool.command, target: "", timeZone: getTimeZone() } : { type: tool.command }));
      dock.append(button);
    }
  };
  // Documentos, Imagens and Downloads belong to the Files app. While it is not
  // installed (absent from the launcher) they opened nothing at all.
  const onFilesLink = (event) => {
    const link = event.target?.closest?.('[data-launch-app="files"]');
    if (!link || root.querySelector('[data-app-launcher] [data-launch-app="files"]')) return;
    event.preventDefault();
    event.stopPropagation();
    postNativeHostMessage(windowRef, { type: "owner-files.open", target: link.dataset.appTarget ?? "", timeZone: getTimeZone() });
  };
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  root.addEventListener?.("click", onFilesLink, true);
  return () => {
    windowRef.removeEventListener("ordax-browser-host", onHostEvent);
    root.removeEventListener?.("click", onFilesLink, true);
  };
}
