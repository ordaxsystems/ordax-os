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

const CHROME_ICON = '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 8h8.5M8.5 14 4.3 6.8M15.5 14l-4.3 7"/>';

const GAME_ICON = '<rect x="3" y="7" width="18" height="10" rx="5"/><path d="M8 10v4M6 12h4M15 11h.01M18 13h.01"/>';
const WINDOWS_ICON = '<rect x="3" y="5" width="18" height="14" rx="1"/><path d="M3 9h18M12 9v10"/>';

const FORGE_TARGET = "forge";

/** Opening the notice of a waiting AI brings Forge, not the Internet app. */
export function withForge(activation, root) {
  return Object.freeze({
    ...activation,
    publish(value) {
      const button = value?.appId === "internet" && value.target === FORGE_TARGET ? root.querySelector('[data-owner-tool="browser"]') : null;
      if (!button) return activation.publish(value);
      button.click();
      return value;
    },
  });
}

export function needsChrome(url) {
  try {
    return /(^|\.)(youtube\.com|youtu\.be|google\.com|gmail\.com)$/.test(new URL(url).hostname);
  } catch {
    return false;
  }
}

/** Tells the host which part of the desktop is free: a program's window goes there. */
export function placeOwnerPanels(windowRef, root) {
  const bar = root.querySelector(".ordax-statusbar")?.getBoundingClientRect?.();
  if (!bar || bar.width < 200 || bar.top < 150) return;
  const [x, right, bottom] = [bar.left, bar.right, bar.top].map(Math.round);
  postNativeHostMessage(windowRef, { type: "owner-panel.place", x, y: 0, width: right - x, height: bottom });
}

const GAME = /\.pck$/i;

/** Windows programs, and games made with Godot, for Files: it opens, or the host says what it needs first. */
export function createWindowsPrograms(windowRef) {
  if (!hasNativeHostBridge(windowRef)) return null;
  const send = (action) => (path) => {
    const type = `${GAME.test(path) ? "owner-games" : "owner-windows"}.${action}`;
    placeOwnerPanels(windowRef, windowRef.document);
    postNativeHostMessage(windowRef, { type, path });
  };
  // Installers say which files their programs open; the host passes it on.
  let endings = new Set();
  windowRef.addEventListener("ordax-browser-host", ({ detail }) => {
    if (detail?.type === "owner-windows.state" && Array.isArray(detail.opens)) endings = new Set(detail.opens);
  });
  return Object.freeze({
    opens: (path) => GAME.test(path) || endings.has(/\.[^./]+$/.exec(path)?.[0].toLowerCase()),
    ask: send("ask"),
    open: send("open"),
    subscribe(listener) {
      const onHostEvent = ({ detail }) => {
        if (["owner-windows.state", "owner-games.state"].includes(detail?.type) && detail.path) listener(detail);
      };
      windowRef.addEventListener("ordax-browser-host", onHostEvent);
      return () => windowRef.removeEventListener("ordax-browser-host", onHostEvent);
    },
  });
}

// Dock buttons for the host's Owner Development windows. The host announces
// them, so profiles without those windows never show a dead button.
export function mountOwnerToolShortcuts(windowRef, root, { getTimeZone = () => "UTC", openApp = () => false, notify = () => {} } = {}) {
  if (!hasNativeHostBridge(windowRef)) return () => {};
  const send = (message) => postNativeHostMessage(windowRef, message);
  let visible = null;
  // Forge is the browser as soon as it is on this machine; until then the
  // Internet app stays exactly as it was.
  let forgeReady = false;
  // Google's login only works in Chrome, so its pages open there when it is here.
  let chrome = { available: false, ready: false, percent: null, failed: false };

  // The tools open over the area between the sidebar and the taskbar, so the
  // clock, the volume and the other apps stay within reach.
  const place = () => placeOwnerPanels(windowRef, root);
  const createButton = (tool, onClick) => {
    const button = windowRef.document.createElement("button");
    button.type = "button";
    button.className = "ordax-dock-shortcut";
    button.dataset.ownerTool = tool.id;
    button.title = tool.label;
    button.setAttribute("aria-label", tool.label);
    button.innerHTML = `<span class="ordax-rail-icon"><svg viewBox="0 0 24 24" aria-hidden="true">${tool.icon}</svg></span><span>${tool.label}</span>`;
    button.addEventListener("click", onClick);
    return button;
  };
  const openTool = (message) => {
    place();
    send(message);
  };

  const openForge = (url = null) => openTool(url === null ? { type: "owner-forge.open" } : { type: "owner-forge.open", url });

  const openChrome = (url = null) => openTool(url === null ? { type: "owner-chrome.open" } : { type: "owner-chrome.open", url });
  const drawChrome = () => {
    const dock = root.querySelector(".ordax-dock-shortcuts");
    let button = dock?.querySelector('[data-owner-tool="chrome"]');
    if (!dock || (!chrome.available && !button)) return;
    if (!button) {
      button = createButton({ id: "chrome", label: "Chrome", icon: CHROME_ICON }, () => openChrome());
      dock.append(button);
    }
    button.hidden = !chrome.available;
    const text = chrome.percent !== null ? `Chrome ${chrome.percent}%` : chrome.failed ? "Chrome: tentar de novo" : "Chrome";
    button.lastElementChild.textContent = text;
    button.title = chrome.ready ? "Chrome" : chrome.percent !== null ? "Baixando o Chrome do Google"
      : chrome.failed ? "O Chrome não pôde ser baixado. Confira a internet e o espaço, e clique de novo"
        : "Baixar o Chrome do Google (150 MB) para entrar no YouTube e no Google";
    button.setAttribute("aria-label", button.title);
  };

  // A Windows program, or a game, has a button only while it is open.
  const drawOpen = (id, icon, title) => {
    const dock = root.querySelector(".ordax-dock-shortcuts");
    let button = dock?.querySelector(`[data-owner-tool="${id}"]`);
    if (!dock || (!title && !button)) return;
    if (!button) {
      button = createButton({ id, label: title, icon }, () => {
        // As on any taskbar: the button of the program in front puts it away.
        if (visible === id) send({ type: "owner-panel.hide" });
        else openTool({ type: `owner-${id}.show` });
      });
      dock.append(button);
    }
    button.hidden = !title;
    if (!title) return;
    button.lastElementChild.textContent = title;
    button.title = title;
    button.setAttribute("aria-label", title);
  };

  // The host alone knows what is installed: its list is drawn after the apps,
  // where the launcher's own search and keys already reach it.
  let installed = "[]";
  const createProgram = ({ id, name }) => {
    const make = (tag, className, ...inside) => {
      const element = Object.assign(windowRef.document.createElement(tag), { className });
      element.append(...inside);
      return element;
    };
    const mark = make("span", "ordax-app-mark");
    mark.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${WINDOWS_ICON}</svg>`;
    const button = make("button", "ordax-launcher-app", mark,
      make("span", "ordax-launcher-app-copy", make("strong", "", name), make("small", "", "Programa do Windows")));
    button.type = "button";
    button.title = name;
    button.setAttribute("aria-label", name);
    button.dataset.ownerTool = "windows-program";
    button.addEventListener("click", () => {
      if (root.querySelector("[data-launcher]")?.hidden === false) root.querySelector("[data-launcher-toggle]")?.click();
      openTool({ type: "owner-windows.start", program: id });
    });
    return button;
  };
  const drawPrograms = (programs) => {
    const grid = root.querySelector("[data-app-launcher]");
    if (!grid || JSON.stringify(programs) === installed) return;
    installed = JSON.stringify(programs);
    for (const old of root.querySelectorAll("[data-windows-programs]")) old.remove();
    for (const program of programs.filter(({ removes }) => !removes)) {
      const button = createProgram(program);
      button.dataset.windowsPrograms = "";
      button.dataset.launcherSearch = `${program.name} Programa do Windows`;
      grid.append(button);
    }
    const removers = programs.filter(({ removes }) => removes);
    if (removers.length === 0) return;
    const more = windowRef.document.createElement("details");
    more.dataset.windowsPrograms = "";
    more.className = "ordax-launcher-removers";
    more.append(Object.assign(windowRef.document.createElement("summary"), { textContent: "Remover programas do Windows" }),
      ...removers.map(createProgram));
    grid.after(more);
  };

  // An AI in Forge stopped and waits for the owner: its button blinks until Forge comes to the front.
  let calling = false;
  const drawCall = () => {
    for (const button of root.querySelectorAll?.('[data-shelf="internet"], [data-owner-tool="browser"]') ?? []) button.dataset.calling = String(calling);
  };
  const onCall = (call) => {
    calling = Boolean(call) && visible !== "forge"; // in front, Forge itself shows who is waiting
    drawCall();
    if (calling) notify({ sourceId: "owner-forge", level: "warning", title: call.title, message: call.message, destination: { appId: "internet", target: FORGE_TARGET } });
  };

  const onHostEvent = (event) => {
    if (event?.detail?.type === "owner-screen.watched") {
      if (event.detail.watched === true) {
        notify({ sourceId: "owner-screen", level: "info", title: "Esta tela está aberta no seu celular", message: "Você pode ver e mexer daqui pelo Forge do celular. Para impedir, abra Acesso remoto." });
      }
      return;
    }
    if (event?.detail?.type === "owner-forge.call") {
      onCall(event.detail.call);
      return;
    }
    if (event?.detail?.type === "owner-windows.state") {
      const { open, path, text, programs = [] } = event.detail;
      drawOpen("windows", WINDOWS_ICON, open);
      drawPrograms(programs);
      // Files shows what is about a file; the launcher is closed by now.
      if (text && !path) notify({ sourceId: "owner-windows", level: "info", title: "Programas do Windows", message: text });
      return;
    }
    if (event?.detail?.type === "owner-games.state") {
      drawOpen("games", GAME_ICON, event.detail.open);
      return;
    }
    if (event?.detail?.type === "owner-chrome.state") {
      const { available, ready, percent, failed } = event.detail;
      chrome = { available: available === true, ready: ready === true, percent: Number.isInteger(percent) ? percent : null, failed: failed === true };
      drawChrome();
      return;
    }
    if (event?.detail?.type === "owner-forge.state") {
      forgeReady = event.detail.ready === true;
      if (root.dataset) root.dataset.forgeBrowser = String(forgeReady);
      return;
    }
    if (event?.detail?.type === "owner-key") {
      if (event.detail.key === "menu") root.querySelector("[data-launcher-toggle]")?.click();
      if (event.detail.key === "files") root.querySelector('[data-owner-tool="files"]')?.click();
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
      if (visible === "forge" && calling) {
        calling = false;
        drawCall();
      }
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
      dock.append(createButton(tool, () => {
        if (tool.id === "browser" && forgeReady) return openForge();
        // The full app replaces the emergency window as soon as it is here.
        if (openApp(tool.id === "browser" ? "internet" : tool.id)) {
          if (visible !== null) send({ type: "owner-panel.hide" });
          return;
        }
        openTool(tool.id === "files" ? { type: tool.command, target: "", timeZone: getTimeZone() } : { type: tool.command });
      }));
    }
    drawChrome();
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
    const inChrome = chrome.ready && needsChrome(event.detail.url);
    if (!inChrome && !forgeReady) return;
    event.preventDefault();
    (inChrome ? openChrome : openForge)(event.detail.url);
  };
  // Anything else the owner opens belongs in front; a popover from the tray
  // only borrows the place and gives it back when it closes.
  const onElsewhere = (event) => {
    if (visible === null) return;
    const control = event.target?.closest?.("button, a[href]");
    if (!control || control.closest(
      "[data-owner-tool], [data-quick-panel], [data-quick-panel-toggle], [data-native-theme-toggle], [data-sidebar-toggle]")) return;
    // Its windows do not cover the desktop: what is used beside them does not put them away.
    if (visible === "windows" && !control.closest(".ordax-statusbar, [data-launcher]")) return;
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
