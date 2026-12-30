import { ASK_COPY, createAsk } from "../../services/ask/requests.mjs";
import { createTextBrain } from "../../services/ask/brain.mjs";
import { createFileActions } from "../../services/ask/files.mjs";
import { ORDERS_COPY, createOrders } from "../../services/ask/orders.mjs";
import { createRemote } from "../../services/ask/remote.mjs";
import { createSetup } from "../../services/ask/setup.mjs";
import { createVoice } from "../../services/ask/voice.mjs";
import { createVisibilityPoll } from "../../services/surface/visibility-poll.mjs";
import { mountAskControls } from "../../surface/ui/ask-controls.mjs";
import { RING_COPY } from "../../services/surface/ring-copy.mjs";
import { LOOK_PREFERENCE_ID } from "../../services/preferences/look.mjs";
import { mountRingLook } from "../../surface/ui/ring-look.mjs";

const HEALTH_URL = "/__ordax/native/dev-health";
const BRAIN_URL = "/__ordax/native/dev-ask";
const SETUP_URL = "/__ordax/native/dev-ask-setup";
const VOICE_URL = "/__ordax/native/dev-ask-voice";
const FILES_URL = "/__ordax/native/dev-ask-files";
const ORDERS_URL = "/__ordax/native/dev-ask-forge";
const ORDERS_MS = 10_000; // while an answer is on its way; otherwise three times slower
const DEVICES_LOOKS = 60; // the list of devices again, every ten minutes
const TAKE_WAIT_MS = 40_000; // the host answers an empty wait before this
const BRAIN_WAIT_MS = 30_000; // the host gives up on the AI before this
const REMINDERS_MS = 30_000;
const RECORDING_WAIT_MS = 45_000; // the host stops by itself at 30 s

async function post(windowRef, url, message, waitMs) {
  const deadline = new windowRef.AbortController();
  const timer = windowRef.setTimeout(() => deadline.abort(), waitMs);
  try {
    const response = await windowRef.fetch(url, {
      method: "POST", cache: "no-store", credentials: "same-origin", signal: deadline.signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(message),
    });
    if (response.status === 204 || response.status === 404) return null;
    const answer = await response.json();
    if (response.ok) return answer;
    throw Object.assign(new Error("The AI gave no answer"), { reason: answer.reason, retryAfter: answer.retryAfter, provider: answer.provider, detail: answer.message ?? undefined });
  } finally {
    windowRef.clearTimeout(timer);
  }
}

/** One question to the AI the owner configured on this device; null without one. */
export async function askBrain(windowRef, question, { waitMs = BRAIN_WAIT_MS } = {}) {
  return (await post(windowRef, BRAIN_URL, question, waitMs))?.text ?? null;
}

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

/** Goes back to the tab that already shows this address; opens one only without it. */
export async function openOnce(windowRef, session, url, { show, open, attempts = 5, waitMs = 600 }) {
  show();
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const { tabs } = session.getSnapshot();
    const found = tabs.find((tab) => tab.url?.startsWith(url));
    if (found) return session.activateTab(found.id);
    // The saved tabs come back a moment after Internet appears.
    if (tabs.some((tab) => tab.url)) break;
    await new Promise((resolve) => { windowRef.setTimeout(resolve, waitMs); });
  }
  return open(url);
}

/**
 * "Peça ao OrdaX" on the Owner Development USB. The host answers the health
 * address only in that profile, so other images keep the launcher bar as it is.
 */
export async function mountOwnerAsk(windowRef, root, { ports, appActivation, browserSession, hasInternetApp, hasApp = () => true, getTimeZone, notifications, preferences, currentSpace = null, onError }) {
  const readHealth = async () => {
    const response = await windowRef.fetch(HEALTH_URL, { cache: "no-store", credentials: "same-origin" });
    return response.ok ? response.json() : null;
  };
  const health = await readHealth();
  if (health === null) return null;

  const openTool = (id) => {
    const button = root.querySelector(`[data-owner-tool="${id}"]`);
    button?.click();
    return button !== null;
  };
  const actions = {
    openApp(appId) {
      if (appId === "internet") return openTool("browser");
      if (appId === "notes" && !hasApp(appId)) return false;
      if (appId === "files" || appId === "remote-access") return openTool(appId);
      appActivation.publish({ appId, target: null });
      return true;
    },
    openSite: (url) => {
      const asked = new windowRef.CustomEvent("ordax:open-site", { detail: { url }, cancelable: true });
      if (!windowRef.dispatchEvent(asked)) return undefined;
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
  const now = () => {
    const time = new Date().toLocaleString("pt-BR", { dateStyle: "full", timeStyle: "short", timeZone: getTimeZone() });
    const space = currentSpace?.read() ?? null;
    return space ? `${time}. Espaço em uso: ${space.name} (pasta ${space.folder})` : time;
  };
  const brain = createTextBrain((question) => askBrain(windowRef, question));
  const forge = typeof health.forge === "string" ? health.forge : null;
  const openForgePage = () => openOnce(windowRef, browserSession, forge, {
    show: () => appActivation.publish({ appId: "internet", target: null }), open: actions.openSite,
  });
  // The Forge of this computer is its browser; before it arrives, its page opens in the Internet app.
  const showForge = () => (root.dataset.forgeBrowser === "true" ? openTool("browser") : openForgePage());
  const orders = createOrders({ send: (message) => post(windowRef, ORDERS_URL, message, BRAIN_WAIT_MS), openForge: forge && showForge });
  const setup = createSetup({ send: (message) => post(windowRef, SETUP_URL, message, BRAIN_WAIT_MS), openPage: actions.openSite, orders });
  const send = (message) => post(windowRef, FILES_URL, message, BRAIN_WAIT_MS);
  const files = createFileActions({
    setup, send, openFolder: actions.openFolder, timeZone: getTimeZone,
    notesOpen: () => root.querySelector('[data-window-id="notes"] [data-app-extension="notes"]') !== null,
  });
  const did = (kind) => send({ action: "did", kind }).catch(onError);
  const voice = createVoice({ setup: setup.api, send: (action) => post(windowRef, VOICE_URL, { action }, action === "wait" ? RECORDING_WAIT_MS : BRAIN_WAIT_MS) });
  const ask = createAsk({ ports: { ...ports, readHealth, now }, actions, brain, files, did, setup, orders });
  const controls = mountAskControls(root, ask, { copy: { ...ASK_COPY, orders: ORDERS_COPY }, voice, onError });
  const title = () => {
    const { tabs, activeTabId } = browserSession.getSnapshot();
    const page = tabs.find((tab) => tab.id === activeTabId);
    return page?.url && page.title ? page.title : null;
  };
  const ring = preferences ? mountRingLook(root, {
    copy: RING_COPY,
    look: {
      get: () => preferences.getSnapshot()[LOOK_PREFERENCE_ID],
      set: (value) => preferences.set(LOOK_PREFERENCE_ID, value),
      subscribe: (listener) => preferences.subscribe(listener),
    },
    actions: {
      ask: (text) => controls?.ask(text),
      openPhotos: () => actions.openFolder("/Imagens"),
      openForge: forge && (() => openForgePage().catch(onError)),
    },
    notifications,
    lastPage: title,
    space: currentSpace,
  }) : null;
  // While the screen is locked the host answers nothing and the reminder waits.
  const reminders = createVisibilityPoll({ documentObject: root.ownerDocument, intervalMs: REMINDERS_MS, task: () => {
    send({ action: "due-reminders" }).then((due) => {
      for (const message of due?.reminders ?? []) notifications.publish({ sourceId: "owner-reminder", level: "info", title: "Lembrete", message: message.slice(0, 360) });
    }).catch(() => {});
  } });
  // An answer takes minutes. It lands where the request was made, or in a notice.
  const shell = root.querySelector("[data-ordax-shell]");
  const tellOrder = (order, reply) => {
    const seen = controls?.update(order.id, reply) === true && shell?.dataset.scene !== "app";
    if (!order.finished || seen) return;
    notifications.publish({
      sourceId: "owner-order", level: "info", title: order.state === "falhou" ? `${order.name} não conseguiu` : `${order.name} respondeu`,
      message: `${order.text.slice(0, 200)} Veja em “${ORDERS_COPY.list}”, na tela inicial.`,
    });
  };
  orders.watch(tellOrder);
  const remote = createRemote({
    send: (message) => post(windowRef, ORDERS_URL, message, message.action === "take" ? TAKE_WAIT_MS : BRAIN_WAIT_MS),
    run: ask.fromDevice,
    show: (reply) => controls?.present(reply) === true,
    notice: (words) => notifications.publish({ sourceId: "owner-remote", level: "info", ...words }),
    isBlocked: () => root.closest("[inert]") !== null,
    onError,
  });
  void remote.start();
  let looks = 0;
  const answers = createVisibilityPoll({ documentObject: root.ownerDocument, intervalMs: ORDERS_MS, task: () => {
    looks += 1;
    if (orders.state.waiting > 0 || looks % 3 === 1) orders.look().catch(() => {});
    if (looks % (orders.knowsDevices ? DEVICES_LOOKS : 6) === 1) orders.learn().catch(() => {});
  } });
  return Object.freeze({
    destroy() {
      remote.stop();
      answers.destroy();
      reminders.destroy();
      ring?.destroy();
      controls?.destroy();
    },
  });
}
