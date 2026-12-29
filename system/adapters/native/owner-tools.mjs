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
export function mountOwnerToolShortcuts(windowRef, root, { getTimeZone = () => "UTC", openApp = () => false } = {}) {
  if (!hasNativeHostBridge(windowRef)) return () => {};
  const send = (message) => postNativeHostMessage(windowRef, message);
  let visible = null;
  // Forge is the browser as soon as it is on this machine; until then the
  // Internet app stays exactly as it was.
  let forgeReady = false;

  // The tools open over the area between the sidebar and the taskbar, so the
  // clock, the volume and the other apps stay within reach.
  const place = () => {
    const bar = root.querySelector(".ordax-statusbar")?.getBoundingClientRect?.();
    if (!bar || bar.width < 200 || bar.top < 150) return;
    const [x, right, bottom] = [bar.left, bar.right, bar.top].map(Math.round);
    send({ type: "owner-panel.place", x, y: 0, width: right - x, height: bottom });
  };
  const openTool = (message) => {
    place();
    send(message);
  };

  const openForge = (url = null) => openTool(url === null ? { type: "owner-forge.open" } : { type: "owner-forge.open", url });

  const onHostEvent = (event) => {
    if (event?.detail?.type === "owner-forge.state") {
      forgeReady = event.detail.ready === true;
      if (root.dataset) root.dataset.forgeBrowser = String(forgeReady);
      return;
    }
    if (event?.detail?.type === "owner-forge.key") {
      // The machine's keys work the same with the browser in front.
      const key = String(event.detail.key).replace(/^Mon/, "");
      windowRef.document.dispatchEvent(new windowRef.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      return;
    }
    if (event?.detail?.type === "owner-panel.state") {
      visible = event.detail.visible ?? null;
      const shell = root.querySelector?.("[data-ordax-shell]");
      if (shell?.dataset) shell.dataset.ownerFront = visible ?? "";
      for (const button of root.querySelectorAll?.('[data-shelf="internet"]') ?? []) button.dataset.front = String(visible === "forge");
      for (const button of root.querySelectorAll?.("[data-owner-tool]") ?? []) {
        button.dataset.active = String(button.dataset.ownerTool === visible);
      }
      return;
    }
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
      button.addEventListener("click", () => {
        if (tool.id === "browser" && forgeReady) return openForge();
        // The full app replaces the emergency window as soon as it is here.
        if (openApp(tool.id === "browser" ? "internet" : tool.id)) {
          if (visible !== null) send({ type: "owner-panel.hide" });
          return;
        }
        openTool(tool.id === "files" ? { type: tool.command, target: "", timeZone: getTimeZone() } : { type: tool.command });
      });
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
    openTool({ type: "owner-files.open", target: link.dataset.appTarget ?? "", timeZone: getTimeZone() });
  };
  const onInternetLink = (event) => {
    if (!forgeReady || !event.target?.closest?.('[data-launch-app="internet"]')) return;
    event.preventDefault();
    event.stopPropagation();
    openForge();
  };
  // The assistant opens sites; whoever takes this event is the browser.
  const onOpenSite = (event) => {
    if (!forgeReady) return;
    event.preventDefault();
    openForge(event.detail.url);
  };
  // Anything else the owner opens belongs in front; a popover from the tray
  // only borrows the place and gives it back when it closes.
  const onElsewhere = (event) => {
    if (visible === null) return;
    const control = event.target?.closest?.("button, a[href]");
    if (!control || control.closest(
      "[data-owner-tool], [data-quick-panel], [data-quick-panel-toggle], [data-native-theme-toggle], [data-sidebar-toggle]")) return;
    send({ type: "owner-panel.hide" });
  };
  const onPopover = (event) => {
    if (visible !== null) send({ type: "owner-panel.suspend", suspended: event.type === "ordax:quick-panel-open" });
  };
  const bar = root.querySelector(".ordax-statusbar");
  const resize = bar && typeof windowRef.ResizeObserver === "function"
    ? new windowRef.ResizeObserver(() => { if (visible !== null) place(); }) : null;
  resize?.observe(bar);
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  windowRef.addEventListener("ordax:open-site", onOpenSite);
  root.addEventListener?.("click", onFilesLink, true);
  root.addEventListener?.("click", onInternetLink, true);
  root.addEventListener?.("click", onElsewhere);
  root.addEventListener?.("ordax:quick-panel-open", onPopover, true);
  root.addEventListener?.("ordax:quick-panel-close", onPopover, true);
  return () => {
    resize?.disconnect();
    root.removeEventListener?.("click", onElsewhere);
    root.removeEventListener?.("ordax:quick-panel-open", onPopover, true);
    root.removeEventListener?.("ordax:quick-panel-close", onPopover, true);
    windowRef.removeEventListener("ordax-browser-host", onHostEvent);
    windowRef.removeEventListener("ordax:open-site", onOpenSite);
    root.removeEventListener?.("click", onInternetLink, true);
    root.removeEventListener?.("click", onFilesLink, true);
  };
}
