import { ASK_COPY, createAsk } from "../../services/ask/requests.mjs";
import { mountAskControls } from "../../surface/ui/ask-controls.mjs";

const HEALTH_URL = "/__ordax/native/dev-health";

/**
 * Opens a page without touching the ones already open. The first time Internet
 * appears its saved tabs come back a moment later and replace anything sent
 * before them, so the page only counts once the browser reports it.
 */
export async function openPage(windowRef, session, url, { attempts = 6, waitMs = 1000 } = {}) {
  const pause = () => new Promise((resolve) => { windowRef.setTimeout(resolve, waitMs); });
  let opened = null;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const { tabs, activeTabId } = session.getSnapshot();
    if (opened !== null && tabs.some((tab) => tab.id === opened)) return;
    const active = tabs.find((tab) => tab.id === activeTabId);
    if (active && !active.url) {
      opened = active.id;
      session.navigate(active.id, url);
      return;
    }
    if (active) {
      let number = tabs.length + 1;
      while (tabs.some((tab) => tab.id === `tab-${number}`)) number += 1;
      opened = `tab-${number}`;
      session.openTab(opened, url);
    }
    await pause();
  }
  const { tabs } = session.getSnapshot();
  if (!tabs.some((tab) => tab.id === opened)) throw new Error("The browser did not open the page");
}

/**
 * "Peça ao OrdaX" on the Owner Development USB. The host answers the health
 * address only in that profile, so other images keep the launcher bar as it is.
 */
export async function mountOwnerAsk(windowRef, root, { ports, appActivation, browserSession, hasInternetApp, onError }) {
  const readHealth = async () => {
    const response = await windowRef.fetch(HEALTH_URL, { cache: "no-store", credentials: "same-origin" });
    return response.ok ? response.json() : null;
  };
  if (await readHealth() === null) return null;

  const openTool = (id) => {
    const button = root.querySelector(`[data-owner-tool="${id}"]`);
    button?.click();
    return button !== null;
  };
  const actions = {
    openApp(appId) {
      if (appId === "internet") return openTool("browser");
      if (appId === "files" || appId === "remote-access") return openTool(appId);
      appActivation.publish({ appId, target: null });
      return true;
    },
    openSite: (url) => {
      if (!hasInternetApp()) throw new Error("Internet is not ready");
      appActivation.publish({ appId: "internet", target: null });
      return openPage(windowRef, browserSession, url);
    },
    openFolder(path) {
      // The Files shortcut already knows which Files is installed.
      const link = root.ownerDocument.createElement("button");
      link.dataset.launchApp = "files";
      link.dataset.appTarget = path;
      link.hidden = true;
      root.append(link);
      link.click();
      link.remove();
    },
  };
  return mountAskControls(root, createAsk({ ports: { ...ports, readHealth }, actions }), { copy: ASK_COPY, onError });
}
